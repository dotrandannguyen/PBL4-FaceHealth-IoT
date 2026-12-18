"""CPU training and frozen-subject evaluation for three snapshots."""

import argparse
import csv
import hashlib
import io
import json
from time import perf_counter

import numpy as np
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from .ai2_temporal_training import RUN_DIR
from .ai2_triplet import FEATURE_NAMES, LABELS, SCHEMA, TripletExtractor, decide, fatigue_scores, predict_triplet
from .ai2_triplet_data import extract_dataset, read_three
from .ai2_upgrade import ensure_videos, mirror_video_index, save_bundle, save_json
from .atomic_storage import atomic_write

ROOT = RUN_DIR / "three-snapshot"
THRESHOLDS = (0.65, 0.70, 0.75, 0.80, 0.85)


def setup():
    backup = ROOT / "previous-models"
    for group, directory in (("temporal-81.08", RUN_DIR), ("temporal-30s", RUN_DIR / "upgrade")):
        for name in ("model.joblib", "metrics.json"):
            destination = backup / group / name
            if not destination.exists():
                atomic_write(destination, (directory / name).read_bytes())
    path = ROOT / "cohort.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    train = json.loads((RUN_DIR / "upgrade" / "cohort.json").read_text(encoding="utf-8"))["subjects"]
    index = mirror_video_index()
    pairs = sorted((sum(index[person, code][1] for code in ("0", "10")), person)
                   for person, label in index if label == "0" and (person, "10") in index and person not in train)
    fresh = [person for _, person in pairs[:5]]
    if len(fresh) != 5:
        raise ValueError("Five independent UTA-RLDD subject pairs are required")
    cohort = dict(subjects=train + fresh, train_subjects=train, test_subjects=fresh,
                  mirror_files={person: [index[person, code] for code in ("0", "10")] for person in fresh})
    save_json(path, cohort)
    return cohort


def metrics(y, predictions):
    labels = (*LABELS, "Unknown")
    matrix = confusion_matrix(y, predictions, labels=labels)[:2]
    report = classification_report(y, predictions, labels=LABELS, output_dict=True, zero_division=0)
    accepted = predictions != "Unknown"
    normal, fatigue = matrix.sum(axis=1)
    return dict(samples=len(y), accuracy_all=float(np.mean(y == predictions)),
                balanced_accuracy_all=report["macro avg"]["recall"],
                accuracy_accepted=float(np.mean(y[accepted] == predictions[accepted])) if accepted.any() else None,
                macro_f1=report["macro avg"]["f1-score"], normal=report["Normal"], fatigue=report["Fatigue"],
                specificity=float(matrix[0, 0] / normal),
                false_positive_rate=float(matrix[0, 1] / normal),
                false_negative_rate=float(matrix[1, 0] / fatigue),
                fatigue_missed_including_unknown=float((matrix[1, 0] + matrix[1, 2]) / fatigue),
                unknown_rate=float(np.mean(~accepted)), coverage=float(np.mean(accepted)),
                confusion_matrix=matrix.tolist(),
                matrix_rows=list(LABELS), matrix_columns=list(labels))


def split_rows(rows, people):
    selected = [row for row in rows if row["subject_id"] in people]
    mask = np.array([row["features"] is not None for row in selected])
    x = np.array([row["features"] for row in selected if row["features"] is not None], dtype=np.float64)
    y = np.array([row["label"] for row in selected])
    groups = np.array([row["subject_id"] for row in selected])
    if set(y) != set(LABELS) or not mask.any():
        raise ValueError("Each cohort must contain both video labels and valid snapshots")
    return x, y, groups, mask


def all_predictions(valid_predictions, mask):
    output = np.full(len(mask), "Unknown", dtype="<U8")
    output[mask] = valid_predictions
    return output


def choose_model(x, y, groups, mask):
    candidates = {
        "random_forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=4,
                                                   class_weight="balanced", n_jobs=-1, random_state=42),
        "extra_trees": ExtraTreesClassifier(n_estimators=200, min_samples_leaf=4,
                                              class_weight="balanced", n_jobs=-1, random_state=42),
        "svm_rbf": make_pipeline(StandardScaler(), SVC(C=1, class_weight="balanced", probability=True,
                                                       random_state=42)),
    }
    y_valid, groups_valid = y[mask], groups[mask]
    folds = list(GroupKFold(5).split(x, y_valid, groups_valid))
    trials = []
    for name, model in candidates.items():
        scores = np.empty(len(x))
        for train, valid in folds:
            assert not set(groups_valid[train]) & set(groups_valid[valid])
            fitted = clone(model).fit(x[train], y_valid[train])
            scores[valid] = fatigue_scores(fitted, x[valid])
        raw = metrics(y, all_predictions(np.where(scores > 0.5, "Fatigue", "Normal"), mask))
        for threshold in THRESHOLDS:
            result = metrics(y, all_predictions(decide(scores, x, threshold), mask))
            trials.append(dict(model=name, threshold=threshold, before=raw, after=result))
    # Prefer both target recalls. When infeasible, cap false alerts and maximize
    # fatigue recall rather than ranking majority-Normal predictions on accuracy.
    def rank(trial):
        a = trial["after"]
        feasible = a["specificity"] >= .95 and a["fatigue"]["recall"] >= .80
        low_fp = a["false_positive_rate"] <= .05
        return feasible, low_fp, a["fatigue"]["recall"], a["macro_f1"], a["specificity"]
    winner = max(trials, key=rank)
    return candidates[winner["model"]], winner, trials


def write_dataset(rows):
    fields = ("subject_id", "session_id", "video_id", "label", "label_source", "start_seconds",
              "spacing_seconds", "rejection")
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow((*fields, *FEATURE_NAMES))
    for row in rows:
        writer.writerow([row[key] for key in fields] + (row["features"] or [""] * len(FEATURE_NAMES)))
    data = stream.getvalue().encode("utf-8")
    atomic_write(ROOT / "features.csv", data)
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=5)
    args = parser.parse_args()
    cohort = setup()
    paths = ensure_videos(cohort, RUN_DIR / "videos")
    videos = {(path.parent.name, "Normal" if path.stem == "0" else "Fatigue"): path for path in paths}
    rows = extract_dataset(videos, ROOT / "clips", RUN_DIR / "upgrade" / "frame-cache", args.workers)
    digest = write_dataset(rows)
    model_path, report_path = ROOT / "model.joblib", ROOT / "metrics.json"
    if model_path.is_file() and report_path.is_file():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report["dataset_sha256"] == digest and report["test_subjects"] == cohort["test_subjects"]:
            print(f"Reusing evaluation: {report['test_after']['accuracy_all']:.2%}", flush=True)
            return
    train, test = map(set, (cohort["train_subjects"], cohort["test_subjects"]))
    if train & test:
        raise ValueError("Train/test subjects overlap")
    x, y, groups, mask = split_rows(rows, train)
    model, selected, trials = choose_model(x, y, groups, mask)
    model.fit(x, y[mask])
    if hasattr(model, "n_jobs"):
        model.set_params(n_jobs=1)
    tx, ty, tg, tm = split_rows(rows, test)
    ts = fatigue_scores(model, tx)
    before = metrics(ty, all_predictions(np.where(ts > 0.5, "Fatigue", "Normal"), tm))
    after = metrics(ty, all_predictions(decide(ts, tx, selected["threshold"]), tm))
    bundle = dict(schema=SCHEMA, feature_names=FEATURE_NAMES, model=model, threshold=selected["threshold"])
    trial_path = videos[cohort["test_subjects"][0], "Normal"]
    benchmark = read_three(trial_path, 60)
    timings = []
    if len(benchmark) == 3:
        with TripletExtractor() as extractor:
            predict_triplet(bundle, extractor, benchmark)
            for _ in range(8):
                start = perf_counter()
                predict_triplet(bundle, extractor, benchmark)
                timings.append((perf_counter() - start) * 1000)
    report = dict(schema=SCHEMA, dataset_sha256=digest, train_subjects=sorted(set(groups)),
                  test_subjects=cohort["test_subjects"], evaluated_test_subjects=sorted(set(tg)),
                  train_rows=len(y), test_rows=len(ty), valid_train_rows=len(x), valid_test_rows=len(tx),
                  training_apparent=metrics(y, all_predictions(model.predict(x), mask)),
                  selection="GroupKFold(5), train out-of-fold predictions only",
                  label_scope="Self-reported video-level labels, not individually rated triplets",
                  selected=selected, validation_trials=trials, test_before=before, test_after=after,
                  cpu_three_images_ms=dict(median=float(np.median(timings)), p95=float(np.percentile(timings, 95)),
                                           source=trial_path.name, runs=len(timings)) if timings else None,
                  feature_importance=sorted(zip(FEATURE_NAMES, map(float, model.feature_importances_)),
                                            key=lambda pair: -pair[1]) if hasattr(model, "feature_importances_") else None)
    save_bundle(model_path, bundle)
    save_json(report_path, report)
    print(f"{selected['model']} @ {selected['threshold']:.2f} | test all {after['accuracy_all']:.2%} | "
          f"fatigue recall {after['fatigue']['recall']:.2%} | unknown {after['unknown_rate']:.2%}", flush=True)


if __name__ == "__main__":
    main()
