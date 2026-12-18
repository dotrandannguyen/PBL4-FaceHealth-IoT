"""Extract or train the standalone two-class AI2 from subject-labelled videos."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
from dataclasses import asdict
import hashlib
import io
import json
import math
from pathlib import Path
import sqlite3
from threading import Event

import numpy as np

from .ai2_temporal import FEATURE_NAMES, LABELS, SCHEMA, TemporalPipeline, WindowSettings
from .atomic_storage import atomic_write


RUN_DIR = Path(__file__).resolve().parents[2] / ".pbl4-run" / "ai2-temporal"
VIDEO_LABELS = {"0": "Normal", "alert": "Normal", "normal": "Normal",
                "10": "Fatigue", "drowsy": "Fatigue", "fatigue": "Fatigue"}
CSV_FIELDS = ("subject_id", "label", "source", "start_seconds", "end_seconds",
              "coverage", "schema", "window_seconds", "sample_fps", *FEATURE_NAMES)


def open_video(path):
    import cv2
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not capture.isOpened() or not math.isfinite(fps) or fps <= 0:
        capture.release()
        raise ValueError(f"Cannot open video or read its FPS: {path}")
    return capture, fps


def video_frames(capture, fps, first_frame, end_frame):
    import cv2
    if round(capture.get(cv2.CAP_PROP_POS_FRAMES)) != first_frame:
        if not capture.set(cv2.CAP_PROP_POS_FRAMES, first_frame):
            raise OSError(f"Cannot seek video to frame {first_frame}")
    last_time = -1
    for index in range(first_frame, end_frame):
        ok, frame = capture.read()
        if not ok:
            break
        timestamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if not math.isfinite(timestamp) or timestamp <= last_time or (first_frame and not timestamp):
            timestamp = index / fps
        if timestamp <= last_time:
            timestamp = last_time + 1 / fps
        last_time = timestamp
        yield frame, timestamp


def discover_videos(root, *, require=True):
    videos = {}
    for path in sorted(root.glob("*/*")):
        label = VIDEO_LABELS.get(path.stem.lower())
        if not label or path.suffix.lower() not in (".mp4", ".mov", ".m4v", ".avi"):
            continue
        key = (path.parent.name, label)
        if key in videos:
            raise ValueError(f"Multiple videos use subject and label {key}")
        videos[key] = path
    if require and not videos:
        raise ValueError(f"No videos found at {root}/<subject_id>/0.mp4 or 10.mp4")
    return videos


def extract_chunk(capture, fps, first_frame, end_frame, settings, subject, label, source, stop):
    attempted, frames = 0, 0
    rows = []
    with TemporalPipeline(settings) as pipeline:
        for frame, timestamp in video_frames(capture, fps, first_frame, end_frame):
            if stop.is_set():
                raise InterruptedError("Extraction interrupted")
            frames += 1
            result = pipeline.feed(frame, timestamp)
            if result is None:
                continue
            attempted += 1
            if result.features is None:
                continue
            row = dict(
                subject_id=subject, label=label, source=source,
                start_seconds=round(result.start, 4), end_seconds=round(result.end, 4),
                coverage=round(result.coverage, 4), schema=SCHEMA,
                window_seconds=settings.seconds, sample_fps=settings.fps,
            )
            row.update(zip(FEATURE_NAMES, result.features))
            rows.append(row)
    if frames < (end_frame - first_frame) * 0.9:
        raise OSError(f"Decode stopped early in {source} near frame {first_frame + frames}")
    return {"attempted": attempted, "rows": rows}


def export_csv(output, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(output, buffer.getvalue().encode("utf-8"))


def extract_dataset(input_dir, output, progress, settings, *, start_seconds, max_seconds, workers=1,
                    subject_ids=None):
    import cv2
    cv2.setNumThreads(1)
    videos = discover_videos(input_dir)
    if subject_ids:
        requested = set(subject_ids)
        if not requested.issubset(subject for subject, _ in videos):
            raise ValueError("Every requested subject must have a video in the input directory")
        videos = {key: path for key, path in videos.items() if key[0] in requested}
    paths = {path.resolve() for path in videos.values()}
    if output.resolve() == progress.resolve() or {output.resolve(), progress.resolve()} & paths:
        raise ValueError("The CSV, progress database and input videos must use distinct paths")
    if start_seconds < 0 or max_seconds < settings.seconds:
        raise ValueError("Use a nonnegative start and process at least one full window")
    if not 1 <= workers <= 4:
        raise ValueError("Use 1 to 4 CPU extraction workers")
    progress.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(progress, timeout=30)) as cache:
        cache.execute("CREATE TABLE IF NOT EXISTS chunks (cache_key TEXT PRIMARY KEY, result TEXT NOT NULL)")
    stop = Event()

    def extract_video(item):
        (subject, label), path = item
        source = path.relative_to(input_dir).as_posix()
        stat = path.stat()
        if stop.is_set():
            return []
        capture, fps = open_video(path)
        cached_count, attempted = 0, 0
        rows = []
        try:
            with closing(sqlite3.connect(progress, timeout=30)) as cache:
                total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
                stop_seconds = min(start_seconds + max_seconds, math.floor(total_frames / fps))
                chunk_seconds = 5 * settings.seconds
                for start in range(start_seconds, stop_seconds, chunk_seconds):
                    if stop.is_set():
                        raise InterruptedError("Extraction interrupted")
                    end = min(start + chunk_seconds, stop_seconds)
                    end = start + (end - start) // settings.seconds * settings.seconds
                    if end == start:
                        break
                    key = json.dumps([SCHEMA, str(path.resolve()), stat.st_size, stat.st_mtime_ns,
                                      settings.seconds, settings.fps, start, end], separators=(",", ":"))
                    saved = cache.execute("SELECT result FROM chunks WHERE cache_key = ?", (key,)).fetchone()
                    if saved:
                        result = json.loads(saved[0])
                        cached_count += 1
                    else:
                        result = extract_chunk(capture, fps, round(start * fps), round(end * fps),
                                               settings, subject, label, source, stop)
                        with cache:
                            cache.execute("INSERT OR IGNORE INTO chunks VALUES (?, ?)", (key, json.dumps(result)))
                    attempted += result["attempted"]
                    rows.extend(result["rows"])
        finally:
            capture.release()
        print(f"{source}: {len(rows)}/{attempted} usable windows, {cached_count} resumed chunks", flush=True)
        return rows

    with ThreadPoolExecutor(max_workers=workers) as executor:
        try:
            all_rows = [row for rows in executor.map(extract_video, videos.items()) for row in rows]
        except BaseException:
            stop.set()
            raise
    if not all_rows:
        raise ValueError("No valid windows were extracted. Check video length and face coverage.")
    export_csv(output, all_rows)
    print(f"Saved {len(all_rows)} feature rows to {output}", flush=True)


def split_by_subject(subjects, labels, test_subjects=None):
    from sklearn.model_selection import GroupShuffleSplit
    if len(set(subjects)) < 3:
        raise ValueError("Need at least three subjects with usable data")
    if test_subjects:
        if not set(test_subjects).issubset(subjects):
            raise ValueError("Every requested test subject must be present in the dataset")
        test_mask = np.isin(subjects, test_subjects)
        candidates = [(np.flatnonzero(~test_mask), np.flatnonzero(test_mask))]
    else:
        candidates = GroupShuffleSplit(n_splits=64, test_size=0.25, random_state=42).split(
            subjects, labels, groups=subjects
        )
    for train, test in candidates:
        if (len(set(subjects[train])) >= 2 and set(labels[train]) == set(LABELS)
                and set(labels[test]) == set(LABELS)):
            return train, test
    raise ValueError("No held-out subject split has both labels in test and at least two training subjects")


def train_model(dataset, model_path, metrics_path, test_subjects=None, *, tune=False):
    import joblib
    import sklearn
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import (
        accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix,
    )
    from sklearn.model_selection import GridSearchCV, GroupKFold
    from sklearn.pipeline import Pipeline
    if len({dataset.resolve(), model_path.resolve(), metrics_path.resolve()}) != 3:
        raise ValueError("Dataset, model and metrics must use distinct paths")
    data = dataset.read_bytes()
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
    specs = {(row["schema"], int(row["window_seconds"]), int(row["sample_fps"])) for row in rows}
    if len(specs) != 1 or next(iter(specs))[0] != SCHEMA:
        raise ValueError("Dataset must contain one supported temporal feature configuration")
    _, seconds, fps = next(iter(specs))
    settings = WindowSettings(seconds, fps)
    features = np.array([[float(row[name]) for name in FEATURE_NAMES] for row in rows])
    labels = np.array([row["label"] for row in rows])
    subjects = np.array([row["subject_id"] for row in rows])
    if not np.isfinite(features).all() or set(labels) != set(LABELS) or "" in subjects:
        raise ValueError("Dataset has invalid features, labels or subject IDs")
    train, test = split_by_subject(subjects, labels, test_subjects)
    forest = RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=42,
                                    min_samples_leaf=3, n_jobs=-1)
    all_features = list(range(len(FEATURE_NAMES)))
    selected = [index for index, name in enumerate(FEATURE_NAMES) if name != "pitch_median_deg"]
    input_columns = [("select", "passthrough", selected)]
    model = Pipeline([("inputs", ColumnTransformer(input_columns)), ("forest", forest)])
    tuning = None
    if tune:
        folds = min(3, len(set(subjects[train])))
        selectors = [[("select", "passthrough", indices)] for indices in (all_features, selected)]
        search = GridSearchCV(
            model, {"inputs__transformers": selectors, "forest__min_samples_leaf": [1, 3, 6],
                       "forest__max_features": ["sqrt", 0.75]},
            cv=GroupKFold(n_splits=folds), scoring="balanced_accuracy", error_score="raise",
        )
        search.fit(features[train], labels[train], groups=subjects[train])
        model = search.best_estimator_
        forest = model.named_steps["forest"]
        selected = model.named_steps["inputs"].transformers[0][2]
        tuning = {"folds": folds, "balanced_accuracy": float(search.best_score_),
                  "params": {key.split("__")[1]: value for key, value in search.best_params_.items()
                             if key.startswith("forest__")}}
    else:
        model.fit(features[train], labels[train])
    predicted = model.predict(features[test])
    report = classification_report(labels[test], predicted, labels=list(LABELS),
                                   output_dict=True, zero_division=0)
    subject_scores = {}
    for subject in sorted(set(subjects[test])):
        mask = subjects[test] == subject
        subject_scores[subject] = {
            "rows": int(mask.sum()), "accuracy": float(accuracy_score(labels[test][mask], predicted[mask])),
            "confusion_matrix": confusion_matrix(labels[test][mask], predicted[mask], labels=list(LABELS)).tolist(),
        }
    metrics = {
        "schema": SCHEMA, "window": asdict(settings),
        "dataset_sha256": hashlib.sha256(data).hexdigest(), "evaluation": "held_out_subjects",
        "train_subjects": sorted(set(subjects[train])), "test_subjects": sorted(set(subjects[test])),
        "train_class_counts": dict(Counter(labels[train])), "test_class_counts": dict(Counter(labels[test])),
        "train_rows": len(train), "test_rows": len(test),
        "accuracy": float(accuracy_score(labels[test], predicted)),
        "balanced_accuracy": float(balanced_accuracy_score(labels[test], predicted)),
        "precision_macro": report["macro avg"]["precision"], "recall_macro": report["macro avg"]["recall"],
        "f1_macro": report["macro avg"]["f1-score"], "classification_report": report,
        "test_by_subject": subject_scores,
        "confusion_matrix_labels": LABELS,
        "confusion_matrix": confusion_matrix(labels[test], predicted, labels=list(LABELS)).tolist(),
        "training_only_group_cv": tuning, "sklearn_version": sklearn.__version__,
        "selected_features": [FEATURE_NAMES[index] for index in selected],
        "model_parameters": forest.get_params(),
    }
    buffer = io.BytesIO()
    joblib.dump(dict(schema=SCHEMA, window=asdict(settings), feature_names=FEATURE_NAMES,
                     model=model, metrics=metrics), buffer, compress=3)
    atomic_write(model_path, buffer.getvalue())
    atomic_write(metrics_path, (json.dumps(metrics, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(metrics, indent=2), flush=True)


def load_model(path):
    import joblib
    bundle = joblib.load(path)
    if bundle.get("schema") != SCHEMA or tuple(bundle.get("feature_names", ())) != FEATURE_NAMES:
        raise ValueError("Model uses a different temporal feature schema")
    settings = WindowSettings(**bundle["window"])
    model = bundle["model"]
    if set(model.classes_) != set(LABELS) or model.n_features_in_ != len(FEATURE_NAMES):
        raise ValueError("Model class or input dimensions do not match AI2")
    return model, settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract")
    extract.add_argument("--input-dir", type=Path, default=RUN_DIR / "videos")
    extract.add_argument("--output", type=Path, default=RUN_DIR / "features.csv")
    extract.add_argument("--progress", type=Path, default=RUN_DIR / "progress.sqlite3")
    extract.add_argument("--seconds", type=int, default=12)
    extract.add_argument("--fps", type=int, default=12)
    extract.add_argument("--start-seconds", type=int, default=60)
    extract.add_argument("--max-seconds", type=int, default=180)
    extract.add_argument("--workers", type=int, default=1)
    extract.add_argument("--subjects", nargs="+", help="Process only the selected subject directories")
    train = commands.add_parser("train")
    train.add_argument("--dataset", type=Path, default=RUN_DIR / "features.csv")
    train.add_argument("--model", type=Path, default=RUN_DIR / "model.joblib")
    train.add_argument("--metrics", type=Path, default=RUN_DIR / "metrics.json")
    train.add_argument("--test-subjects", nargs="+")
    train.add_argument("--tune", action="store_true", help="Tune tree settings on grouped training folds only")
    args = parser.parse_args()
    try:
        if args.command == "extract":
            extract_dataset(args.input_dir, args.output, args.progress, WindowSettings(args.seconds, args.fps),
                            start_seconds=args.start_seconds, max_seconds=args.max_seconds, workers=args.workers,
                            subject_ids=args.subjects)
        else:
            train_model(args.dataset, args.model, args.metrics, args.test_subjects, tune=args.tune)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Stopped. Finished extraction chunks are saved and can be resumed.\n")


if __name__ == "__main__":
    main()
