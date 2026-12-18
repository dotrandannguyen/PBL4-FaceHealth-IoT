"""Run and resume the independent CPU-only AI2 accuracy upgrade."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter, sleep
from urllib.parse import quote, urlencode
from urllib.request import urlopen

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import GroupKFold, RandomizedSearchCV

from .ai2_features_v2 import FEATURE_NAMES, SCHEMA, summarize_v2
from .ai2_run import SUBJECTS, TEST_SUBJECTS
from .ai2_temporal import LABELS
from .ai2_temporal_training import RUN_DIR, discover_videos
from .ai2_upgrade_cache import FPS, cache_videos
from .atomic_storage import atomic_write

ROOT = RUN_DIR / "upgrade"
BACKUP = RUN_DIR / "backup-81.08"
WINDOWS = (12, 20, 30)
PARAMS = dict(n_estimators=[200, 300, 500], max_depth=[10, 15, 20, None],
              min_samples_split=[2, 5, 10], min_samples_leaf=[1, 2, 4],
              max_features=["sqrt", "log2", 0.5], class_weight=["balanced", "balanced_subsample"])


def save_json(path, value):
    atomic_write(path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def save_bundle(path, bundle):
    stream = io.BytesIO()
    joblib.dump(bundle, stream, compress=3)
    atomic_write(path, stream.getvalue())


def importance(estimator, names):
    return sorted(zip(names, map(float, estimator.feature_importances_)), key=lambda pair: -pair[1])


def backup_and_audit():
    BACKUP.mkdir(parents=True, exist_ok=True)
    for name in ("model.joblib", "features.csv", "metrics.json"):
        target = BACKUP / name
        if not target.exists():
            atomic_write(target, (RUN_DIR / name).read_bytes())
    report = json.loads((BACKUP / "metrics.json").read_text(encoding="utf-8"))
    data = (BACKUP / "features.csv").read_bytes()
    if hashlib.sha256(data).hexdigest() != report["dataset_sha256"]:
        raise ValueError("Baseline CSV and evaluation hash differ")
    model = joblib.load(BACKUP / "model.joblib")
    forest = model["model"].named_steps["forest"]
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    people_test = set(report["test_subjects"])
    people_train = set(report["train_subjects"])
    train = [row for row in rows if row["subject_id"] in people_train]
    predicted_train = model["model"].predict([[float(row[name]) for name in model["feature_names"]] for row in train])
    test_features = [[float(row[name]) for name in model["feature_names"]]
                     for row in rows if row["subject_id"] in people_test][:30]
    model["model"].predict_proba(test_features[:1])
    started = perf_counter()
    for sample in test_features:
        model["model"].predict_proba([sample])
    baseline_ms = (perf_counter() - started) * 1000 / len(test_features)
    with sqlite3.connect(RUN_DIR / "progress.sqlite3") as db:
        clips = [json.loads(row[0]) for row in db.execute("SELECT result FROM chunks")]
    audit = {
        "confusion_matrix": report["confusion_matrix"],
        "accuracy": report["accuracy"], "balanced_accuracy": report["balanced_accuracy"],
        "prediction_ms_per_window": baseline_ms,
        "train_accuracy": float(accuracy_score([row["label"] for row in train], predicted_train)),
        "people_overlap": sorted(people_train & people_test),
        "feature_importance_impurity": importance(forest, report["selected_features"]),
        "cached_rejected_windows": sum(item["attempted"] - len(item["rows"]) for item in clips),
        "cached_attempted_windows": sum(item["attempted"] for item in clips),
        "mean_usable_window_coverage": float(np.mean([float(row["coverage"]) for row in rows])),
        "quality_scope": "Baseline checkpoint includes pilot chunks; rejected window coverage was not stored.",
        "baseline_model_sha256": hashlib.sha256((BACKUP / "model.joblib").read_bytes()).hexdigest(),
    }
    save_json(ROOT / "baseline_audit.json", audit)
    return audit


def mirror_video_index():
    from scripts.download_utarldd_subset import MIRROR
    endpoint = MIRROR.replace("/download/", "/list/").rstrip("/")
    index = {}
    query = {"pageSize": 100}
    while True:
        with urlopen(endpoint + "?" + urlencode(query), timeout=25) as response:
            page = json.load(response)
        for entry in page["datasetFiles"]:
            remote = entry["name"]
            parts = remote.split("/")
            clip = Path(parts[-1])
            if (len(parts) == 4 and parts[0].startswith("Fold") and parts[-2].isdecimal()
                    and clip.stem in ("0", "10") and clip.suffix.lower() in (".mp4", ".mov", ".m4v", ".avi")):
                person = f"F{parts[0][4]}_{int(parts[-2]):02d}"
                index[person, clip.stem] = [remote, entry["totalBytes"]]
        if not page.get("nextPageToken"):
            break
        query["pageToken"] = page["nextPageToken"]
    return index


def load_or_create_cohort():
    path = ROOT / "cohort.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    index = mirror_video_index()
    pairs = sorted((sum(index[person, label][1] for label in ("0", "10")), person)
                   for person, code in index if code == "0" and (person, "10") in index and person not in SUBJECTS)
    new = [person for _, person in pairs[:15]]
    fresh = sorted(new, key=lambda s: hashlib.sha256(("pbl4-v2-holdout:" + s).encode()).digest())[:7]
    if len(new) < 15:
        raise ValueError("Public mirror did not list enough original video pairs")
    cohort = {"subjects": sorted([*SUBJECTS, *new]), "fresh_test": sorted(fresh),
              "mirror_files": {person: [index[person, code] for code in ("0", "10")] for person in new}}
    save_json(path, cohort)
    return cohort


def ensure_videos(cohort, videos):
    present = discover_videos(videos, require=False)
    from scripts.download_utarldd_subset import MIRROR
    files = cohort.get("mirror_files", {})
    missing_files = []
    for person, entries in files.items():
        for remote, size in entries:
            clip = Path(remote)
            path = videos / person / (clip.stem + clip.suffix.lower())
            if not path.is_file() or path.stat().st_size != size:
                missing_files.append((remote, size, path))
    if sum(size for _, size, _ in missing_files) > 26 * 1024 ** 3:
        raise ValueError("Selected video downloads exceed the 26 GiB budget")

    def fetch(item):
        remote, size, path = item
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".part")
        for attempt in range(3):
            try:
                with urlopen(MIRROR + quote(remote, safe=""), timeout=60) as response:
                    if response.headers.get("Content-Length") != str(size):
                        raise OSError(f"Unexpected mirror response size: {remote}")
                    with partial.open("wb") as output:
                        for block in iter(lambda: response.read(2 ** 20), b""):
                            output.write(block)
                if partial.stat().st_size != size:
                    raise OSError(f"Incomplete mirror download: {remote}")
                partial.replace(path)
                break
            except OSError:
                if attempt == 2:
                    raise
                sleep(2 ** attempt)
        print(f"Downloaded {path.parent.name}/{path.name}", flush=True)

    with ThreadPoolExecutor(3) as executor:
        list(executor.map(fetch, missing_files))
    if missing_files:
        present = discover_videos(videos)
    missing = [person for person in cohort["subjects"] if any(
        (person, label) not in present or present[person, label].stat().st_size == 0 for label in LABELS)]
    if missing:
        script = Path(__file__).resolve().parents[1] / "scripts" / "download_utarldd_subset.py"
        subprocess.run([sys.executable, "-B", str(script), "--output", str(videos), "--archives",
                         *map(str, cohort.get("archives", range(1, 11))), "--subjects", *missing,
                         "--budget-mib", "26000"], check=True)
        present = discover_videos(videos)
    return [present[person, label] for person in cohort["subjects"] for label in LABELS]


def window_data(paths, seconds):
    size = FPS * seconds
    rows, rejected = [], 0
    valid_slots, total_slots = 0, 0
    per_clip = {}
    for path in paths:
        person, code = path.stem.rsplit("_", 1)
        label = "Normal" if code == "0" else "Fatigue"
        with np.load(path, allow_pickle=False) as cache:
            slots = cache["slots"]
            origin = int(cache["start"])
        clip_valid = int(np.isfinite(slots).all(axis=1).sum())
        valid_slots += clip_valid
        total_slots += len(slots)
        clip_rows = len(rows)
        clip_rejected = rejected
        for start in range(0, len(slots) - size + 1, size):
            coverage, features = summarize_v2(slots[start:start + size], FPS)
            if features is None:
                rejected += 1
            else:
                rows.append((person, label, origin + start / FPS, coverage, *features))
        per_clip[path.stem] = dict(label=label, usable_face_slots=clip_valid, total_slots=len(slots),
                                   accepted_windows=len(rows) - clip_rows, rejected_windows=rejected - clip_rejected)
    return rows, {"accepted_windows": len(rows), "rejected_windows": rejected,
                  "usable_face_slots": valid_slots, "total_slots": total_slots, "by_clip": per_clip}


def arrays(rows, people):
    selected = [row for row in rows if row[0] in people]
    return np.asarray([row[4:] for row in selected]), np.asarray([row[1] for row in selected]), [row[0] for row in selected]


def evaluate(model, rows, subjects):
    x, y, groups = arrays(rows, subjects)
    if set(y) != set(LABELS):
        raise ValueError("Evaluation cohort must contain both labels")
    predicted = model.predict(x)
    model.predict(x[:1])
    started = perf_counter()
    for sample in x[:min(100, len(x))]:
        model.predict_proba([sample])
    elapsed = (perf_counter() - started) * 1000 / min(100, len(x))
    report = classification_report(y, predicted, labels=list(LABELS), output_dict=True, zero_division=0)
    by_subject = {}
    for person in sorted(set(groups)):
        mask = np.asarray(groups) == person
        by_subject[person] = {"windows": int(mask.sum()), "accuracy": float(accuracy_score(y[mask], predicted[mask]))}
    return dict(subjects=sorted(set(groups)), rows=len(y), accuracy=float(accuracy_score(y, predicted)),
                balanced_accuracy=float(balanced_accuracy_score(y, predicted)),
                macro_f1=report["macro avg"]["f1-score"], by_label={label: report[label] for label in LABELS},
                by_subject=by_subject,
                confusion_matrix=confusion_matrix(y, predicted, labels=list(LABELS)).tolist(),
                label_order=LABELS, prediction_ms_per_window=elapsed)


def train_upgrade(paths, cohort, baseline):
    legacy = set(TEST_SUBJECTS)
    fresh = set(cohort["fresh_test"])
    train = set(cohort["subjects"]) - legacy - fresh
    assert not (legacy & fresh or train & fresh or train & legacy)
    signature = hashlib.sha256(json.dumps(
        [SCHEMA, "group-rf-8x3-v1", cohort, baseline["baseline_model_sha256"],
         [(path.name, path.stat().st_size, path.stat().st_mtime_ns) for path in paths]], sort_keys=True
    ).encode()).hexdigest()
    if (ROOT / "model.joblib").is_file() and (ROOT / "metrics.json").is_file():
        saved = json.loads((ROOT / "metrics.json").read_text(encoding="utf-8"))
        if saved.get("run_signature") == signature:
            print(f"Reusing completed upgrade. Fresh Accuracy {saved['fresh_test']['accuracy']:.2%}", flush=True)
            return
    trials, datasets, models = {}, {}, {}
    for seconds in WINDOWS:
        rows, quality = window_data(paths, seconds)
        datasets[seconds] = (rows, quality)
        x, y, groups = arrays(rows, train)
        if set(groups) != train or set(y) != set(LABELS):
            raise ValueError(f"Missing training subjects or labels at {seconds}s")
        digest = hashlib.sha256(x.tobytes() + y.tobytes() + "|".join(groups).encode()).hexdigest()
        checkpoint = ROOT / f"search-{seconds}s.joblib"
        saved = joblib.load(checkpoint) if checkpoint.is_file() else {}
        if saved.get("key") != (SCHEMA, digest, "group-rf-8x3-v1"):
            search = RandomizedSearchCV(
                RandomForestClassifier(random_state=42, n_jobs=-1), PARAMS, n_iter=8,
                scoring={"balanced_accuracy": "balanced_accuracy", "macro_f1": "f1_macro"},
                cv=GroupKFold(3), refit=lambda result: int(np.argmax(
                    (result["mean_test_balanced_accuracy"] + result["mean_test_macro_f1"]) / 2)),
                n_jobs=1, random_state=42, error_score="raise",
            )
            search.fit(x, y, groups=groups)
            i = search.best_index_
            saved = dict(key=(SCHEMA, digest, "group-rf-8x3-v1"), model=search.best_estimator_,
                         params=search.best_params_, balanced_accuracy=float(search.cv_results_["mean_test_balanced_accuracy"][i]),
                         macro_f1=float(search.cv_results_["mean_test_macro_f1"][i]))
            save_bundle(checkpoint, saved)
        models[seconds] = saved["model"]
        trials[seconds] = {key: saved[key] for key in ("params", "balanced_accuracy", "macro_f1")}
        print(f"Training CV {seconds}s: balanced={saved['balanced_accuracy']:.2%}, F1={saved['macro_f1']:.2%}", flush=True)
    seconds = max(WINDOWS, key=lambda s: (trials[s]["balanced_accuracy"] + trials[s]["macro_f1"], -s))
    rows, quality = datasets[seconds]
    model = models[seconds]
    model.set_params(n_jobs=1)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("subject_id", "label", "start_seconds", "coverage", *FEATURE_NAMES))
    writer.writerows(rows)
    atomic_write(ROOT / "features.csv", stream.getvalue().encode())
    result = dict(run_signature=signature, window_seconds=seconds, fps=FPS, train_cv=trials, search_configurations=24,
                  train_fit=evaluate(model, rows, train), fresh_test=evaluate(model, rows, fresh),
                  legacy_test=evaluate(model, rows, legacy), baseline_legacy_accuracy=baseline["accuracy"],
                  data_quality=quality, feature_importance_impurity=importance(model, FEATURE_NAMES),
                  test_protocol="Only training groups selected duration and parameters; fresh and legacy test were excluded.")
    save_bundle(ROOT / "model.joblib", dict(schema=SCHEMA, feature_names=FEATURE_NAMES,
                window={"seconds": seconds, "fps": FPS}, model=model, metrics=result))
    save_json(ROOT / "metrics.json", result)
    print(f"Selected {seconds}s | fresh Accuracy={result['fresh_test']['accuracy']:.2%} | "
          f"same people as baseline Accuracy={result['legacy_test']['accuracy']:.2%}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    baseline = backup_and_audit()
    if args.audit_only:
        print(json.dumps(baseline, indent=2))
        return
    cohort = load_or_create_cohort()
    paths = ensure_videos(cohort, RUN_DIR / "videos")
    cache = cache_videos(paths, ROOT / "frame-cache", args.workers)
    train_upgrade(cache, cohort, baseline)


if __name__ == "__main__":
    main()
