"""CPU-only retraining of the existing three-frame cache, with nested group evaluation."""

import argparse
import csv
import hashlib
import io
import json
import time
from collections import Counter

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.model_selection import ParameterSampler, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from .ai2_temporal_training import RUN_DIR
from .ai2_triplet import FEATURE_NAMES, SCHEMA, TripletExtractor, fatigue_scores, predict_triplet, score_band
from .ai2_triplet_data import read_three
from .ai2_triplet_train import ROOT as PREVIOUS, all_predictions, metrics
from .ai2_upgrade import save_bundle, save_json
from .atomic_storage import atomic_write

ROOT = RUN_DIR / "triplet-retrain"
DYNAMIC = [i for i, n in enumerate(FEATURE_NAMES)
           if n.endswith(("_std", "_range", "_delta", "_max_step", "_count"))
           or n.startswith(("relative_eye_opening_", "eye_asymmetry_"))]
BANDS = [(round(c - margin, 2), c) for c in (.4, .45, .5, .55, .6, .65, .7, .75, .8)
         for margin in (0, .10)]


def candidates():
    tree_params = dict(n_estimators=[100, 200, 300, 500], max_depth=[5, 10, 15, 20, None],
                       min_samples_split=[2, 5, 10], min_samples_leaf=[1, 2, 4, 8],
                       max_features=["sqrt", "log2", .5], class_weight=["balanced", "balanced_subsample"],
                       features=["all", "dynamic"])
    extra_params = {**tree_params, "class_weight": ["balanced"]}
    svm_params = dict(C=[.25, .5, 1., 2., 4.], gamma=["scale", .01, .05], features=["all", "dynamic"])
    return [(name, params) for name, options in (
        ("random_forest", tree_params), ("extra_trees", extra_params), ("svm", svm_params))
            for params in ParameterSampler(options, n_iter=10, random_state=42)]


def estimator(name, spec, jobs):
    params = dict(spec)
    columns = DYNAMIC if params.pop("features") == "dynamic" else list(range(len(FEATURE_NAMES)))
    select = ColumnTransformer([("features", "passthrough", columns)])
    if name == "svm":
        return make_pipeline(select, StandardScaler(), SVC(**params, probability=True, random_state=42,
                                                            class_weight="balanced"))
    kind = RandomForestClassifier if name == "random_forest" else ExtraTreesClassifier
    return make_pipeline(select, kind(**params, n_jobs=jobs, random_state=42))


def load_data():
    raw = (PREVIOUS / "features.csv").read_bytes()
    with io.StringIO(raw.decode("utf-8")) as stream:
        rows = list(csv.DictReader(stream))
    duplicate_cross_person = {}
    for row in rows:
        if not row["rejection"]:
            key = tuple(row[name] for name in FEATURE_NAMES)
            duplicate_cross_person.setdefault(key, set()).add(row["subject_id"])
    duplicates = {key for key, people in duplicate_cross_person.items() if len(people) > 1}
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=[*rows[0], "dataset_source", "face_quality"], lineterminator="\n")
    writer.writeheader()
    for row in rows:
        if not row["rejection"] and tuple(row[name] for name in FEATURE_NAMES) in duplicates:
            row["rejection"] = "CROSS_SUBJECT_DUPLICATE"
        writer.writerow(dict(row, dataset_source="UTA-RLDD", face_quality=row["rejection"] or "PASS_PROXY"))
    data = stream.getvalue().encode()
    atomic_write(ROOT / "features.csv", data)
    valid = np.array([not row["rejection"] for row in rows])
    features = np.array([[float(row[name]) for name in FEATURE_NAMES] if ok else [0.] * len(FEATURE_NAMES)
                         for row, ok in zip(rows, valid)])
    labels = np.array([row["label"] for row in rows])
    groups = np.array([row["subject_id"] for row in rows])
    return features, labels, groups, valid, hashlib.sha256(data).hexdigest(), Counter(
        row["rejection"] or "PASS_PROXY" for row in rows)


def weighted_fit(model, x, y, groups, indices):
    counts = Counter(groups[indices])
    weights = np.array([len(indices) / (len(counts) * counts[group]) for group in groups[indices]])
    step = model.steps[-1][0]
    return model.fit(x[indices], y[indices], **{step + "__sample_weight": weights})


def group_folds(x, y, groups, indices, folds, seed):
    splitter = StratifiedGroupKFold(folds, shuffle=True, random_state=seed)
    for train, test in splitter.split(x[indices], y[indices], groups[indices]):
        t, v = indices[train], indices[test]
        assert not set(groups[t]) & set(groups[v])
        yield t, v


def predictions(model, x, valid, indices, bands):
    usable = valid[indices]
    scores = fatigue_scores(model, x[indices][usable])
    return all_predictions(score_band(scores, *bands), usable)


def rank(report):
    recall = report["fatigue"]["recall"]
    fpr = report["false_positive_rate"]
    feasible = recall >= .65 and fpr <= .10
    utility = (.7 * report["balanced_accuracy_all"] + .3 * report["macro_f1"]
               - .35 * max(.65 - recall, 0.) - .30 * max(fpr - .10, 0.))
    return feasible, utility, recall


def select(x, y, groups, valid, indices, run, deadline, jobs):
    folds = list(group_folds(x, y, groups, indices, 3, 71))
    trials = []
    for ordinal, (algorithm, params) in enumerate(candidates()):
        checkpoint = run / f"{ordinal:02}.json"
        if checkpoint.exists():
            trials.append(json.loads(checkpoint.read_text(encoding="utf-8")))
            continue
        if time.monotonic() >= deadline:
            break
        scores = np.zeros(len(y))
        for t, v in folds:
            model = weighted_fit(estimator(algorithm, params, jobs), x, y, groups, t[valid[t]])
            if valid[v].any():
                scores[v[valid[v]]] = fatigue_scores(model, x[v[valid[v]]])
        bands, result = max(
            ((b, metrics(y[indices], all_predictions(score_band(scores[indices][valid[indices]], *b),
                                                     valid[indices]))) for b in BANDS),
            key=lambda item: rank(item[1]))
        trial = dict(algorithm=algorithm, params=params, band=bands, validation=result, status="complete")
        save_json(checkpoint, trial)
        trials.append(trial)
    if not trials:
        return None, trials
    # Break exact ties in favor of Random Forest.
    winner = max(trials, key=lambda t: (*rank(t["validation"]), t["algorithm"] == "random_forest"))
    return winner, trials


def tune_fit(winner, x, y, groups, valid, indices, jobs):
    fitted = weighted_fit(estimator(winner["algorithm"], winner["params"], jobs),
                          x, y, groups, indices[valid[indices]])
    if hasattr(fitted.steps[-1][1], "n_jobs"):
        fitted.steps[-1][1].set_params(n_jobs=1)
    return fitted


def benchmark(bundle, subject):
    video = next((p for p in (RUN_DIR / "videos" / subject).glob("0.*")
                  if p.suffix.lower() in (".mp4", ".m4v", ".mov", ".avi")), None)
    if video is None:
        return None
    elapsed, results = [], []
    with TripletExtractor() as extractor:
        for _ in range(8):
            start = time.perf_counter()
            frames = read_three(video, 60)
            t = time.perf_counter()
            results.append(predict_triplet(bundle, extractor, frames)["label"])
            end = time.perf_counter()
            elapsed.append(((t - start) * 1000, (end - t) * 1000, (end - start) * 1000))
    return {"decode_seek_inference_median_ms": float(np.median(elapsed, axis=0)[2]),
            "three_images_extraction_and_prediction_median_ms": float(np.median(elapsed, axis=0)[1]),
            "images_pipeline_p95_ms": float(np.percentile(np.array(elapsed)[:, 1], 95)),
            "source_replay": video.name, "results": results, "pilot_runs": len(results)}


def plots(report):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    m = report["historical_holdout"]
    fig, ax = plt.subplots(figsize=(6.4, 4.3))
    matrix = np.array(m["confusion_matrix"])
    ax.imshow(matrix, cmap="Blues")
    ax.set_xticks(range(3), m["matrix_columns"])
    ax.set_yticks(range(2), m["matrix_rows"])
    ax.set(xlabel="Prediction", ylabel="Video label", title="Three snapshots | historical UTA holdout")
    for a, b in np.ndindex(matrix.shape):
        ax.text(b, a, str(matrix[a, b]), ha="center", va="center",
                color="white" if matrix[a, b] > matrix.max() / 2 else "black")
    fig.tight_layout()
    fig.savefig(ROOT / "confusion_matrix.png", dpi=160)
    plt.close(fig)
    if report["feature_importance"]:
        top = report["feature_importance"][:12][::-1]
        fig, ax = plt.subplots(figsize=(7.6, 5.2))
        ax.barh([f[0] for f in top], [f[1] for f in top], color="#206a7a")
        ax.set(title="Feature importance | impurity-based", xlabel="Mean decrease in impurity")
        fig.tight_layout()
        fig.savefig(ROOT / "feature_importance.png", dpi=160)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-minutes", type=float, default=210)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if not 0 < args.budget_minutes <= 240 or not 1 <= args.jobs <= 12:
        parser.error("Use 0 < budget <= 240 minutes and 1-12 CPU jobs")
    deadline = time.monotonic() + args.budget_minutes * 60
    ROOT.mkdir(parents=True, exist_ok=True)
    x, y, groups, valid, digest, quality = load_data()
    report_path = ROOT / "metrics.json"
    if report_path.is_file() and (ROOT / "model.joblib").is_file():
        saved = json.loads(report_path.read_text(encoding="utf-8"))
        if saved["dataset_sha256"] == digest and saved["nested_completed_folds"] == 4:
            if not (ROOT / "confusion_matrix.png").is_file():
                plots(saved)
            print(f"Reusing completed result: {saved['historical_holdout']['accuracy_all']:.2%}", flush=True)
            return
    experiment = ROOT / "search-v1" / digest
    prior = json.loads((PREVIOUS / "metrics.json").read_text())
    previous_test = set(prior["test_subjects"])
    historical = np.flatnonzero(np.isin(groups, list(previous_test)))
    development = np.flatnonzero(~np.isin(groups, list(previous_test)))
    selection, trials = select(x, y, groups, valid, development, experiment / "development", deadline, args.jobs)
    if selection is None:
        raise SystemExit("Budget expired before a candidate completed; rerun to resume")
    model = tune_fit(selection, x, y, groups, valid, development, args.jobs)
    bundle = dict(schema=SCHEMA, feature_names=FEATURE_NAMES, model=model, policy="score_band",
                  normal_below=selection["band"][0], threshold=selection["band"][1])
    save_bundle(ROOT / "model.joblib", bundle)
    assert not set(groups[historical]) & set(groups[development])
    fit = predictions(model, x, valid, development, selection["band"])
    held = predictions(model, x, valid, historical, selection["band"])
    forest = model.steps[-1][1]
    names = np.array(FEATURE_NAMES)[model.steps[0][1].transformers[0][2]]
    importances = sorted(zip(names.tolist(), map(float, forest.feature_importances_)),
                         key=lambda p: -p[1]) if hasattr(forest, "feature_importances_") else None
    report = dict(dataset_sha256=digest, label_scope="Self-reported states at video level; not individual triplet labels.",
                  dataset_sources=["UTA-RLDD"], quality_counts=quality, selection=selection,
                  validation_trials=trials, train_fit=metrics(y[development], fit),
                  historical_holdout=metrics(y[historical], held), previous_historical_holdout=prior["test_after"],
                  train_people=sorted(set(groups[development])), historical_people=sorted(previous_test),
                  feature_importance=importances,
                  cpu=benchmark(bundle, prior["test_subjects"][0]), nested_completed_folds=0)
    save_json(report_path, report)
    outer = []
    for fold, (t, v) in enumerate(group_folds(x, y, groups, np.arange(len(y)), 4, 19)):
        path = experiment / f"outer-{fold}.json"
        if path.exists():
            outer.append(json.loads(path.read_text()))
            continue
        winner, choices = select(x, y, groups, valid, t, experiment / f"inner-{fold}", deadline, args.jobs)
        if winner is None or len(choices) < len(candidates()):
            break
        local = tune_fit(winner, x, y, groups, valid, t, args.jobs)
        pred = predictions(local, x, valid, v, winner["band"])
        outer.append({"indices": v.tolist(), "predictions": pred.tolist(),
                      "subjects": sorted(set(groups[v])), "winner": winner})
        save_json(path, outer[-1])
        print(f"Nested group fold {fold + 1}/4 saved.", flush=True)
    report["nested_completed_folds"] = len(outer)
    if outer:
        indices = np.concatenate([o["indices"] for o in outer])
        assert len(indices) == len(set(indices))
        yp = np.concatenate([o["predictions"] for o in outer])
        report["nested_group_cv"] = metrics(y[indices], yp)
        report["nested_test_people"] = sorted(set(groups[indices]))
    report["test_protocol"] = ("Historical holdout excludes its five subjects from this model fit and selection. "
                               "Nested folds are subject-disjoint within this run, on a corpus seen in earlier work. "
                               "Neither constitutes a new independent RGB collection.")
    save_json(report_path, report)
    plots(report)
    print(f"{selection['algorithm']} | historical all {report['historical_holdout']['accuracy_all']:.2%} | "
          f"nested folds {len(outer)}/4", flush=True)


if __name__ == "__main__":
    main()
