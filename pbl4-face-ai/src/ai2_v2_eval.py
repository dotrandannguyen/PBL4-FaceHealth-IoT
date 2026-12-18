"""Independent evaluation, calibration, visible-cue audit, and --stdio replay for AI2 v2."""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import cv2
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .ai2_temporal_training import RUN_DIR, discover_videos, open_video
from .ai2_triplet_train import all_predictions, metrics
from .ai2_upgrade import save_bundle, save_json
from .ai2_v2_features import AI2V2Extractor, SCHEMA_V2, V2_RUN_DIR, summarize_triplet_v2
from .ai2_v2_infer import DEFAULT_CONFIG_PATH

CODEX_CSV = RUN_DIR / "triplet-retrain" / "features.csv"
CODEX_METRICS = RUN_DIR / "triplet-retrain" / "metrics.json"
VIDEOS_DIR = RUN_DIR / "videos"

_WORKER_STATE = threading.local()
_WORKER_EXTRACTORS: list[AI2V2Extractor] = []
_WORKER_LOCK = threading.Lock()


def _get_mesh_extractor() -> AI2V2Extractor:
    ext = getattr(_WORKER_STATE, "mesh_ext", None)
    if ext is None:
        ext = AI2V2Extractor(use_onnx=False)
        _WORKER_STATE.mesh_ext = ext
        with _WORKER_LOCK:
            _WORKER_EXTRACTORS.append(ext)
    return ext


def _get_onnx_extractor() -> AI2V2Extractor:
    ext = getattr(_WORKER_STATE, "onnx_ext", None)
    if ext is None:
        ext = AI2V2Extractor(use_onnx=True, intra_threads=2)
        _WORKER_STATE.onnx_ext = ext
        with _WORKER_LOCK:
            _WORKER_EXTRACTORS.append(ext)
    return ext


def _close_worker_extractors():
    with _WORKER_LOCK:
        for ext in _WORKER_EXTRACTORS:
            ext.close()
        _WORKER_EXTRACTORS.clear()


def _read_triplet_at(cap, fps: float, start_sec: float, spacing_sec: float) -> list[np.ndarray]:
    step = max(1, round(spacing_sec * fps))
    anchor = max(0, round(start_sec * fps))
    if not cap.set(cv2.CAP_PROP_POS_FRAMES, anchor):
        return []
    frames = []
    target_offsets = {0, step, 2 * step}
    for offset in range(2 * step + 1):
        if not cap.grab():
            break
        if offset in target_offsets:
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                return []
            frames.append(frame.copy())
    return frames if len(frames) == 3 else []


def _extract_codex_video(args):
    video_id, video_rows, historical_set = args
    subject = video_rows[0]["subject_id"]
    label = video_rows[0]["label"]
    cache_file = V2_RUN_DIR / "cache_a" / f"{subject}_{label}.json"
    if cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    use_onnx = subject in historical_set
    extractor = _get_onnx_extractor() if use_onnx else _get_mesh_extractor()
    video_path = VIDEOS_DIR / video_id
    cap, fps = open_video(video_path)
    ordered = sorted(video_rows, key=lambda r: float(r["start_seconds"]))
    plan = {}
    batches = {}
    for idx_row, row in enumerate(ordered):
        anchor = max(0, round(float(row["start_seconds"]) * fps))
        step = max(1, round(float(row["spacing_seconds"]) * fps))
        batches[idx_row] = [None, None, None]
        for pos in range(3):
            plan.setdefault(anchor + pos * step, []).append((idx_row, pos))

    try:
        if plan:
            first, last = min(plan), max(plan)
            if first:
                cap.set(cv2.CAP_PROP_POS_FRAMES, first)
            for frame_idx in range(first, last + 1):
                if not cap.grab():
                    break
                if frame_idx in plan:
                    ok, frame = cap.retrieve()
                    for idx_row, pos in plan[frame_idx]:
                        batches[idx_row][pos] = frame.copy() if (ok and frame is not None) else None
    finally:
        cap.release()

    out_rows = []
    for idx_row, row in enumerate(ordered):
        frames = [f for f in batches[idx_row] if f is not None]
        obs, reason = extractor.extract_triplet(frames) if len(frames) == 3 else (None, "VIDEO_FRAME_UNAVAILABLE")
        out_rows.append({
            "subject_id": subject,
            "video_id": video_id,
            "label": label,
            "start_seconds": float(row["start_seconds"]),
            "spacing_seconds": float(row["spacing_seconds"]),
            "codex_rejection": row["rejection"],
            "rejection": reason,
            "observations": obs,
        })
    save_json(cache_file, out_rows)
    valid_cnt = sum(r["rejection"] is None for r in out_rows)
    tag = "Mesh+ONNX" if use_onnx else "Mesh"
    print(f"[Cache A | {tag}] {video_id}: {valid_cnt}/{len(out_rows)} valid", flush=True)
    return out_rows


def build_cache_a(workers: int, historical_set: set[str]) -> list[dict]:
    cache_path = V2_RUN_DIR / "uta_codex_cache.json"
    if cache_path.is_file():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    with CODEX_CSV.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    by_video = {}
    for r in rows:
        by_video.setdefault(r["video_id"], []).append(r)
    tasks = [(vid, vrows, historical_set) for vid, vrows in sorted(by_video.items())]
    cv2.setNumThreads(1)
    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            merged = [r for chunk in ex.map(_extract_codex_video, tasks) for r in chunk]
    finally:
        _close_worker_extractors()
    save_json(cache_path, merged)
    return merged


def _select_threshold_fpr_capped(y_true: np.ndarray, scores: np.ndarray, valid_mask: np.ndarray, max_fpr: float = 0.10):
    """Maximize Fatigue recall then Balanced Accuracy under hard FPR <= max_fpr."""
    best = None
    for th in np.round(np.linspace(0.15, 0.90, 76), 2):
        preds_valid = np.where(scores[valid_mask] >= th, "Fatigue", "Normal")
        preds_all = all_predictions(preds_valid, valid_mask)
        rep = metrics(y_true, preds_all)
        fpr = rep["false_positive_rate"]
        rec = rep["fatigue"]["recall"]
        bal = rep["balanced_accuracy_all"]
        key = (fpr <= max_fpr, -max(0.0, fpr - max_fpr), rec, bal, -th)
        if best is None or key > best[0]:
            best = (key, float(th), rep)
    return best[1], best[2]


def _evaluate_candidate(name: str, rows: list[dict], y: np.ndarray, groups: np.ndarray, valid: np.ndarray,
                        historical_set: set[str], model_fn, predict_scores_fn):
    cv = StratifiedGroupKFold(5, shuffle=True, random_state=42)
    oof_scores = np.zeros(len(rows), dtype=np.float64)
    for tr, te in cv.split(np.zeros(len(rows)), y, groups):
        assert not set(groups[tr]) & set(groups[te])
        tr_valid = tr[valid[tr]]
        te_valid = te[valid[te]]
        fitted = model_fn([rows[i] for i in tr_valid], y[tr_valid])
        oof_scores[te_valid] = predict_scores_fn(fitted, [rows[i] for i in te_valid])

    th_cv, rep_cv = _select_threshold_fpr_capped(y, oof_scores, valid, max_fpr=0.10)
    y_bin = (y[valid] == "Fatigue").astype(int)
    auc_cv = float(roc_auc_score(y_bin, oof_scores[valid]))

    hist_mask = np.isin(groups, list(historical_set))
    dev_idx = np.flatnonzero(~hist_mask & valid)
    hist_idx = np.flatnonzero(hist_mask)
    assert not set(groups[dev_idx]) & set(groups[hist_idx])

    dev_all_idx = np.flatnonzero(~hist_mask)
    dev_cv = StratifiedGroupKFold(3, shuffle=True, random_state=71)
    dev_oof = np.zeros(len(dev_all_idx), dtype=np.float64)
    for tr, te in dev_cv.split(np.zeros(len(dev_all_idx)), y[dev_all_idx], groups[dev_all_idx]):
        tr_g = dev_all_idx[tr]
        te_g = dev_all_idx[te]
        tr_v = tr_g[valid[tr_g]]
        te_v = te[valid[te_g]]
        m_local = model_fn([rows[i] for i in tr_v], y[tr_v])
        dev_oof[te_v] = predict_scores_fn(m_local, [rows[i] for i in dev_all_idx[te_v]])
    th_hold, _ = _select_threshold_fpr_capped(y[dev_all_idx], dev_oof, valid[dev_all_idx], max_fpr=0.10)

    final_dev_model = model_fn([rows[i] for i in dev_idx], y[dev_idx])
    hist_valid_idx = np.flatnonzero(hist_mask & valid)
    hist_scores = predict_scores_fn(final_dev_model, [rows[i] for i in hist_valid_idx])
    hist_preds_valid = np.where(hist_scores >= th_hold, "Fatigue", "Normal")
    rep_hold = metrics(y[hist_idx], all_predictions(hist_preds_valid, valid[hist_idx]))
    auc_hold = float(roc_auc_score((y[hist_valid_idx] == "Fatigue").astype(int), hist_scores))

    all_valid_idx = np.flatnonzero(valid)
    deploy_model = model_fn([rows[i] for i in all_valid_idx], y[all_valid_idx])
    return {
        "name": name,
        "cv_5fold": {"threshold": th_cv, "roc_auc": auc_cv, **rep_cv},
        "historical_holdout": {"threshold": th_hold, "roc_auc": auc_hold, **rep_hold},
        "_deploy_model": deploy_model,
        "_deploy_threshold": th_cv,
    }


def evaluate_cache_a(rows: list[dict], historical_set: set[str], onnx_cache_b_th: float) -> dict:
    y = np.array([r["label"] for r in rows])
    groups = np.array([r["subject_id"] for r in rows])
    valid = np.array([r["rejection"] is None for r in rows])

    c_rf = _evaluate_candidate(
        "blendshapes_rf", rows, y, groups, valid, historical_set,
        lambda subset, ys: RandomForestClassifier(
            n_estimators=200, min_samples_leaf=4, class_weight="balanced", random_state=42, n_jobs=-1
        ).fit(np.stack([summarize_triplet_v2(r["observations"]) for r in subset]), ys),
        lambda m, subset: m.predict_proba(
            np.stack([summarize_triplet_v2(r["observations"]) for r in subset])
        )[:, list(m.classes_).index("Fatigue")],
    )

    c_lr = _evaluate_candidate(
        "blendshapes_logreg", rows, y, groups, valid, historical_set,
        lambda subset, ys: make_pipeline(
            StandardScaler(), LogisticRegression(C=0.5, class_weight="balanced", max_iter=1000, random_state=42)
        ).fit(np.stack([summarize_triplet_v2(r["observations"]) for r in subset]), ys),
        lambda m, subset: m.predict_proba(
            np.stack([summarize_triplet_v2(r["observations"]) for r in subset])
        )[:, list(m.classes_).index("Fatigue")],
    )

    # Zero-shot MobileViT-v2 ONNX on the 5 historical holdout subjects (no threshold fit on holdout)
    hist_mask = np.isin(groups, list(historical_set))
    hist_idx = np.flatnonzero(hist_mask)
    hist_valid_idx = np.flatnonzero(hist_mask & valid)
    onnx_scores = np.array(
        [sorted(rows[i]["observations"][j]["p_onnx"] for j in range(3))[1] for i in hist_valid_idx],
        dtype=np.float64,
    )
    onnx_hold = {"roc_auc": float(roc_auc_score((y[hist_valid_idx] == "Fatigue").astype(int), onnx_scores))}
    for label_th, th in (("0.35", 0.35), ("0.50", 0.50), ("0.65", 0.65), ("cache_b_th", float(onnx_cache_b_th))):
        preds = np.where(onnx_scores >= th, "Fatigue", "Normal")
        onnx_hold[label_th] = {"threshold": th, **metrics(y[hist_idx], all_predictions(preds, valid[hist_idx]))}

    return {
        "blendshapes_rf": c_rf,
        "blendshapes_logreg": c_lr,
        "onnx_only_holdout": onnx_hold,
    }


def _scan_visible_video(item):
    (subject, label), path = item
    cache_file = V2_RUN_DIR / "cache_b" / f"{subject}_{label}.json"
    if cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    cap, fps = open_video(path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    stride_frames = max(1, round(12.0 * fps))
    mesh_ext = _get_mesh_extractor()
    onnx_ext = _get_onnx_extractor()
    samples = []
    try:
        candidates = []
        scan_range = range(round(5 * fps), max(0, total_frames - round(2 * fps)), stride_frames)
        for step_num, frame_idx in enumerate(scan_range):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            obs, _ = mesh_ext.observe(fr, with_onnx=False)
            if obs is None:
                continue
            is_eye = obs["blink_min"] >= 0.65
            is_yawn = obs["jaw_open"] >= 0.55 and obs["squint_mean"] >= 0.30
            is_talk = 0.25 <= obs["jaw_open"] < 0.55 and not is_eye
            if label == "Fatigue" and (is_eye or is_yawn):
                candidates.append((frame_idx, "eye" if is_eye else "yawn", obs["blink_min"] + obs["jaw_open"]))
                if len(candidates) >= 12:
                    break
            elif label == "Normal":
                kind = "blink1" if is_eye else ("talk" if is_talk else "open")
                candidates.append((frame_idx, kind, obs["sharpness"]))
                if step_num >= 30 and sum(c[1] == "open" for c in candidates) >= 4:
                    break

        picked = []
        if label == "Fatigue":
            yawns = [c for c in candidates if c[1] == "yawn"]
            eyes = [c for c in candidates if c[1] == "eye"]
            for pool in (yawns, eyes):
                for c in pool:
                    if len(picked) >= 6:
                        break
                    if all(abs(c[0] - p[0]) >= round(8 * fps) for p in picked):
                        picked.append(c)
        else:
            for kind, quota in (("blink1", 2), ("talk", 2), ("open", 2)):
                pool = [c for c in candidates if c[1] == kind]
                if pool:
                    idxs = np.linspace(0, len(pool) - 1, min(quota, len(pool)), dtype=int)
                    for idx in idxs:
                        picked.append(pool[idx])

        for anchor, kind, _ in picked:
            frames = _read_triplet_at(cap, fps, anchor / fps, 0.25)
            if len(frames) != 3:
                continue
            obs_list = []
            for f in frames:
                o, _ = mesh_ext.observe(f, with_onnx=False)
                if o is None:
                    break
                obs_list.append(o)
            if len(obs_list) != 3:
                continue
            eye_cnt = sum(o["blink_min"] >= 0.65 for o in obs_list)
            yawn_cnt = sum(o["jaw_open"] >= 0.55 and o["squint_mean"] >= 0.30 for o in obs_list)
            if label == "Fatigue":
                if not (eye_cnt >= 2 or yawn_cnt >= 2):
                    continue
                cue_type = "yawn_2of3" if yawn_cnt >= 2 else "eye_closed_2of3"
            else:
                if eye_cnt >= 2 or yawn_cnt >= 2:
                    continue
                cue_type = "single_blink" if eye_cnt == 1 else kind
            p_onnx = onnx_ext.score_crops([o.pop("_crop") for o in obs_list])
            samples.append({
                "subject_id": subject,
                "video_id": f"{subject}/{path.name}",
                "label": label,
                "cue_type": cue_type,
                "start_seconds": round(anchor / fps, 2),
                "p_onnx": [round(float(p), 4) for p in p_onnx],
                "blink_min": [round(o["blink_min"], 4) for o in obs_list],
                "jaw_open": [round(o["jaw_open"], 4) for o in obs_list],
            })
    finally:
        cap.release()
    save_json(cache_file, samples)
    print(f"[Cache B] {subject}/{path.name} ({label}): {len(samples)} visible-cue triplets", flush=True)
    return samples


def build_and_eval_cache_b(workers: int = 2, historical_set: set[str] | None = None) -> dict:
    cache_path = V2_RUN_DIR / "uta_visible_cues.json"
    if cache_path.is_file():
        samples = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        videos = discover_videos(VIDEOS_DIR)
        cv2.setNumThreads(1)
        try:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                samples = [row for chunk in ex.map(_scan_visible_video, sorted(videos.items())) for row in chunk]
        finally:
            _close_worker_extractors()
        save_json(cache_path, samples)

    # Evaluate zero-shot MobileViT-v2 ONNX independently (no MediaPipe rule scoring here!)
    y = np.array([s["label"] for s in samples])
    scores = np.array([sorted(s["p_onnx"])[1] for s in samples], dtype=np.float64)
    auc = float(roc_auc_score((y == "Fatigue").astype(int), scores))

    results = {}
    for th in (0.35, 0.50, 0.65):
        results[str(th)] = metrics(y, np.where(scores >= th, "Fatigue", "Normal"))
    best_th, best_rep = _select_threshold_fpr_capped(y, scores, np.ones(len(y), dtype=bool), max_fpr=0.10)

    by_cue = {}
    for cue in sorted({s["cue_type"] for s in samples}):
        sub = [s for s in samples if s["cue_type"] == cue]
        sub_scores = np.array([sorted(s["p_onnx"])[1] for s in sub])
        by_cue[cue] = {"count": len(sub), "predicted_fatigue_rate": float((sub_scores >= best_th).mean())}

    _render_sanity_grid(samples, historical_set or set())
    return {
        "samples": len(samples),
        "subjects": len({s["subject_id"] for s in samples}),
        "class_counts": dict(Counter(y.tolist())),
        "roc_auc_onnx_zeroshot": auc,
        "onnx_at_thresholds": results,
        "onnx_best_fpr10": {"threshold": best_th, **best_rep},
        "breakdown_by_cue": by_cue,
    }


def _render_sanity_grid(samples: list[dict], historical_set: set[str]):
    rng = np.random.default_rng(42)
    f_pool = [s for s in samples if s["label"] == "Fatigue"]
    n_pool = [s for s in samples if s["label"] == "Normal"]
    f_pick = sorted(f_pool, key=lambda s: (s["subject_id"] not in historical_set, rng.random()))[:12]
    n_pick = sorted(n_pool, key=lambda s: (s["subject_id"] not in historical_set, rng.random()))[:12]
    picked = f_pick + n_pick
    if not picked:
        return
    tw, th = 192, 108
    rows_img = []
    for s in picked:
        cap, fps = open_video(VIDEOS_DIR / s["video_id"])
        frames = _read_triplet_at(cap, fps, s["start_seconds"], 0.25)
        cap.release()
        if len(frames) != 3:
            continue
        strip = np.hstack([cv2.resize(f, (tw, th), interpolation=cv2.INTER_AREA) for f in frames])
        bar = np.zeros((28, strip.shape[1], 3), dtype=np.uint8)
        color = (80, 120, 255) if s["label"] == "Fatigue" else (120, 220, 120)
        txt = f"{s['video_id']} @{s['start_seconds']}s | {s['label']} ({s['cue_type']}) | p_onnx={s['p_onnx']}"
        cv2.putText(bar, txt, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
        rows_img.append(np.vstack([bar, strip]))
    if rows_img:
        cv2.imwrite(str(V2_RUN_DIR / "sanity_check_grid.jpg"), np.vstack(rows_img), [int(cv2.IMWRITE_JPEG_QUALITY), 88])


def plot_comparison(codex_report: dict, v2_holdout: dict, v2_cv: dict, v2_name: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    panels = [
        ("Codex Nested CV (35 subj)", np.array(codex_report["nested_group_cv"]["confusion_matrix"]),
         codex_report["nested_group_cv"]["accuracy_all"], codex_report["nested_group_cv"]["false_positive_rate"]),
        (f"AI2 v2 5-fold CV ({v2_name})", np.array(v2_cv["confusion_matrix"]),
         v2_cv["accuracy_all"], v2_cv["false_positive_rate"]),
        ("Codex Holdout (5 subj)", np.array(codex_report["historical_holdout"]["confusion_matrix"]),
         codex_report["historical_holdout"]["accuracy_all"], codex_report["historical_holdout"]["false_positive_rate"]),
        (f"AI2 v2 Holdout ({v2_name})", np.array(v2_holdout["confusion_matrix"]),
         v2_holdout["accuracy_all"], v2_holdout["false_positive_rate"]),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.2))
    cols = ["Normal", "Fatigue", "Unknown"]
    rows = ["Normal", "Fatigue"]
    for ax, (title, mat, acc, fpr) in zip(axes.flat, panels):
        ax.imshow(mat, cmap="Blues")
        ax.set_xticks(range(3), cols)
        ax.set_yticks(range(2), rows)
        ax.set_title(f"{title}\nAcc={acc:.1%} | FPR={fpr:.1%}", fontsize=10)
        ax.set(xlabel="Prediction", ylabel="True label")
        for r, c in np.ndindex(mat.shape):
            ax.text(c, r, str(mat[r, c]), ha="center", va="center",
                    color="white" if mat[r, c] > mat.max() * 0.5 else "black")
    fig.tight_layout()
    fig.savefig(V2_RUN_DIR / "confusion_matrix_v2.png", dpi=160)
    plt.close(fig)


def _encode_payload(frames):
    encoded = []
    for f in frames:
        if f is None:
            encoded.append("not-a-valid-jpeg")
        else:
            ok, buf = cv2.imencode(".jpg", f)
            encoded.append(base64.b64encode(buf.tobytes()).decode("ascii") if ok else "")
    return json.dumps(encoded)


def _benchmark_stdio_only(config_path: Path, benchmark_frames: list[np.ndarray], runs: int = 5) -> dict:
    proc = subprocess.Popen(
        [sys.executable, "-B", "-m", "src.ai2_v2_infer", "--model", str(config_path), "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    payload = _encode_payload(benchmark_frames)
    times = []
    try:
        # 1 warmup
        proc.stdin.write(payload + "\n")
        proc.stdin.flush()
        proc.stdout.readline()
        for _ in range(runs):
            t0 = time.perf_counter()
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()
            proc.stdout.readline()
            times.append((time.perf_counter() - t0) * 1000.0)
        proc.stdin.close()
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    return {
        "median": round(float(np.median(times)), 2),
        "p95": round(float(np.percentile(times, 95)), 2),
        "runs": len(times),
    }


def run_stdio_replay(config_path: Path, people: list[str]) -> tuple[dict, list[np.ndarray]]:
    from .ai2_triplet_data import read_three

    cases_inputs = []
    benchmark_frames = None
    for person in people:
        for file_label, video_label in (("0", "Normal"), ("10", "Fatigue")):
            video = next((p for p in (VIDEOS_DIR / person).glob(file_label + ".*")
                          if p.suffix.lower() in (".mp4", ".m4v", ".mov", ".avi")), None)
            if not video:
                continue
            for anchor in (60, 90):
                frames = read_three(video, anchor)
                cases_inputs.append((f"{person}/{video.name}@{anchor}", frames, "UTA-RLDD RGB replay", video_label))
                if benchmark_frames is None and file_label == "0" and len(frames) == 3:
                    benchmark_frames = frames

    assert benchmark_frames is not None
    faults = [
        ("two_images", benchmark_frames[:2], "simulated", None),
        ("damaged_image", [None, *benchmark_frames[1:]], "simulated", None),
        ("no_face", [np.zeros_like(f) for f in benchmark_frames], "simulated", None),
        ("blur", [cv2.GaussianBlur(f, (61, 61), 14) for f in benchmark_frames], "simulated", None),
        ("low_light", [(f * 0.1).astype(np.uint8) for f in benchmark_frames], "simulated", None),
        ("overexposure", [cv2.convertScaleAbs(f, alpha=0.5, beta=200) for f in benchmark_frames], "simulated", None),
        ("two_faces", [np.concatenate((f, f), axis=1) for f in benchmark_frames], "simulated", None),
    ]
    all_cases = cases_inputs + faults

    proc = subprocess.Popen(
        [sys.executable, "-B", "-m", "src.ai2_v2_infer", "--model", str(config_path), "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    results = []
    try:
        for name, frames, prov, vlabel in all_cases:
            payload = _encode_payload(frames)
            t0 = time.perf_counter()
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            elapsed = (time.perf_counter() - t0) * 1000.0
            parsed = json.loads(line)
            results.append({
                "case": name, "provenance": prov, "video_label": vlabel,
                "stdio_roundtrip_ms": round(elapsed, 2), **parsed,
            })

        bench_payload = _encode_payload(benchmark_frames)
        bench_times = []
        for _ in range(8):
            t0 = time.perf_counter()
            proc.stdin.write(bench_payload + "\n")
            proc.stdin.flush()
            proc.stdout.readline()
            bench_times.append((time.perf_counter() - t0) * 1000.0)
        proc.stdin.close()
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()

    sim_unknown = sum(1 for r in results if r["provenance"] == "simulated" and r["label"] == "Unknown")
    replay_report = {
        "jpeg_request_cpu_ms": {
            "median": round(float(np.median(bench_times)), 2),
            "p95": round(float(np.percentile(bench_times, 95)), 2),
            "runs": len(bench_times),
        },
        "simulated_faults_unknown": f"{sim_unknown}/{len(faults)}",
        "cases": results,
    }
    save_json(V2_RUN_DIR / "replay_v2.json", replay_report)
    return replay_report, benchmark_frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    codex = json.loads(CODEX_METRICS.read_text(encoding="utf-8"))
    historical_set = set(codex["historical_people"])

    print("Step 3.1: Building / loading Cache A (1,680 Codex triplets; ONNX on holdout only)...", flush=True)
    cache_a = build_cache_a(args.workers, historical_set)

    print("Step 3.2: Building / evaluating Cache B (Visible-Cue Subset, zero-shot ONNX)...", flush=True)
    cache_b_report = build_and_eval_cache_b(args.workers, historical_set)
    print(f"Cache B zero-shot ONNX: samples={cache_b_report['samples']} | AUC={cache_b_report['roc_auc_onnx_zeroshot']:.3f} | "
          f"Best@FPR<=10%: th={cache_b_report['onnx_best_fpr10']['threshold']} "
          f"Acc={cache_b_report['onnx_best_fpr10']['accuracy_all']:.2%} "
          f"RecF={cache_b_report['onnx_best_fpr10']['fatigue']['recall']:.2%} "
          f"FPR={cache_b_report['onnx_best_fpr10']['false_positive_rate']:.2%}", flush=True)

    print("Step 3.3: Evaluating Blendshapes RF/LogReg (35 subj) + ONNX holdout...", flush=True)
    candidates = evaluate_cache_a(cache_a, historical_set, cache_b_report["onnx_best_fpr10"]["threshold"])

    def _rank_cand(c):
        cv = c["cv_5fold"]
        return (cv["false_positive_rate"] <= 0.10, cv["balanced_accuracy_all"], cv["fatigue"]["recall"], cv["roc_auc"])

    winner = max((candidates["blendshapes_rf"], candidates["blendshapes_logreg"]), key=_rank_cand)
    print(f"Default CPU winner: {winner['name']} | CV Acc={winner['cv_5fold']['accuracy_all']:.2%} | "
          f"FPR={winner['cv_5fold']['false_positive_rate']:.2%} | RecF={winner['cv_5fold']['fatigue']['recall']:.2%} | "
          f"AUC={winner['cv_5fold']['roc_auc']:.3f}", flush=True)

    # Save default fast CPU config (config_v2.json + model_v2.joblib)
    save_bundle(V2_RUN_DIR / "model_v2.joblib", winner["_deploy_model"])
    cfg_default = {
        "schema": SCHEMA_V2,
        "policy": winner["name"],
        "model_file": "model_v2.joblib",
        "threshold": winner["_deploy_threshold"],
        "normal_below": winner["_deploy_threshold"],
        "min_flagged_frames": 2,
        "min_sharpness": 20.0,
    }
    save_json(DEFAULT_CONFIG_PATH, cfg_default)

    # Save optional visible-cue ONNX config (config_v2_onnx.json)
    onnx_cfg_path = V2_RUN_DIR / "config_v2_onnx.json"
    cfg_onnx = {
        "schema": SCHEMA_V2,
        "policy": "onnx_only",
        "threshold": cache_b_report["onnx_best_fpr10"]["threshold"],
        "normal_below": cache_b_report["onnx_best_fpr10"]["threshold"],
        "min_flagged_frames": 2,
        "min_sharpness": 20.0,
        "intra_threads": 2,
    }
    save_json(onnx_cfg_path, cfg_onnx)

    print("Step 3.4: Running --stdio replay & CPU benchmarks...", flush=True)
    replay_report, bench_frames = run_stdio_replay(DEFAULT_CONFIG_PATH, codex["historical_people"])
    onnx_cpu_ms = _benchmark_stdio_only(onnx_cfg_path, bench_frames, runs=5)

    summary_candidates = {
        "blendshapes_rf": {k: v for k, v in candidates["blendshapes_rf"].items() if not k.startswith("_")},
        "blendshapes_logreg": {k: v for k, v in candidates["blendshapes_logreg"].items() if not k.startswith("_")},
        "onnx_only_holdout": candidates["onnx_only_holdout"],
    }
    full_metrics = {
        "schema": SCHEMA_V2,
        "selected_default_policy": winner["name"],
        "selected_default_threshold": winner["_deploy_threshold"],
        "onnx_visible_cue_threshold": cache_b_report["onnx_best_fpr10"]["threshold"],
        "codex_reference": {
            "nested_group_cv": codex["nested_group_cv"],
            "historical_holdout": codex["historical_holdout"],
            "cpu_jpeg_ms": 134.97,
        },
        "cache_a_summary": {
            "total": len(cache_a),
            "valid": sum(r["rejection"] is None for r in cache_a),
            "quality_counts": dict(Counter(r["rejection"] or "PASS" for r in cache_a)),
        },
        "cache_a_candidates": summary_candidates,
        "cache_b_visible_cues": cache_b_report,
        "replay_summary": {
            "default_jpeg_request_cpu_ms": replay_report["jpeg_request_cpu_ms"],
            "onnx_jpeg_request_cpu_ms": onnx_cpu_ms,
            "simulated_faults_unknown": replay_report["simulated_faults_unknown"],
        },
    }
    save_json(V2_RUN_DIR / "metrics_v2.json", full_metrics)
    plot_comparison(codex, winner["historical_holdout"], winner["cv_5fold"], winner["name"])
    print("Done! Saved metrics_v2.json, confusion_matrix_v2.png, replay_v2.json, sanity_check_grid.jpg", flush=True)


if __name__ == "__main__":
    main()
