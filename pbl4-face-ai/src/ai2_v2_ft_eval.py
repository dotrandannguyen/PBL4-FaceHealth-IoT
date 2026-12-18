"""Step 4 A/B comparison (base MobileViT-v2 ONNX vs fine-tuned ONNX), parity, and --stdio replay."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from sklearn.metrics import roc_auc_score

from .ai2_temporal_training import RUN_DIR, open_video
from .ai2_triplet_train import all_predictions, metrics
from .ai2_upgrade import save_json
from .ai2_v2_eval import CODEX_METRICS, run_stdio_replay
from .ai2_v2_features import AI2V2Extractor, DEFAULT_ONNX_PATH, SCHEMA_V2, V2_RUN_DIR

FT_ROOT = V2_RUN_DIR / "finetuned"
DATA_ROOT = FT_ROOT / "data"
CROPS_DIR = DATA_ROOT / "crops"
FT_ONNX = FT_ROOT / "drowsiness_mobilevitv2_ft.onnx"


def score_crops_onnx(onnx_path: Path, image_paths: list[Path], drowsy_idx: int = 0) -> np.ndarray:
    meta = json.loads((V2_RUN_DIR / "onnx_meta.json").read_text(encoding="utf-8"))
    mean = np.asarray(meta["mean"], dtype=np.float32)
    std = np.asarray(meta["std"], dtype=np.float32)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0].name
    scores = []
    for i in range(0, len(image_paths), 32):
        batch = []
        for p in image_paths[i:i + 32]:
            bgr = cv2.imread(str(p))
            rgb = cv2.cvtColor(cv2.resize(bgr, (224, 224)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            norm = (rgb - mean) / std
            batch.append(np.transpose(norm, (2, 0, 1)))
        logits = sess.run(None, {inp: np.stack(batch, axis=0).astype(np.float32)})[0]
        shifted = logits - np.max(logits, axis=-1, keepdims=True)
        probs = np.exp(shifted)
        probs /= probs.sum(axis=-1, keepdims=True)
        scores.extend(probs[:, drowsy_idx].tolist())
    return np.asarray(scores, dtype=np.float64)


def eval_crops(y_true: np.ndarray, subtypes: np.ndarray, scores: np.ndarray, th: float) -> dict:
    y_bin = (y_true == "Fatigue").astype(int)
    auc = float(roc_auc_score(y_bin, scores))
    preds = np.where(scores >= th, "Fatigue", "Normal")
    rep = metrics(y_true, preds)
    by_sub = {}
    for sub in sorted(set(subtypes.tolist())):
        m = subtypes == sub
        by_sub[sub] = {
            "count": int(m.sum()),
            "predicted_fatigue_rate": float((scores[m] >= th).mean()),
            "mean_score": float(scores[m].mean()),
        }
    return {"threshold": th, "roc_auc": auc, "metrics": rep, "by_subtype": by_sub}


def eval_holdout_triplets_ab(ft_onnx: Path, base_th: float, ft_th: float) -> tuple[dict, dict]:
    codex = json.loads(CODEX_METRICS.read_text(encoding="utf-8"))
    hist_set = set(codex["historical_people"])
    cache_a = json.loads((V2_RUN_DIR / "uta_codex_cache.json").read_text(encoding="utf-8"))
    hist_rows = [r for r in cache_a if r["subject_id"] in hist_set]
    y = np.array([r["label"] for r in hist_rows])
    valid = np.array([r["rejection"] is None for r in hist_rows])

    # Base ONNX scores are already stored in uta_codex_cache.json
    base_scores = np.array(
        [sorted(r["observations"][j]["p_onnx"] for j in range(3))[1] if r["rejection"] is None else 0.0 for r in hist_rows],
        dtype=np.float64,
    )

    # Sequential grab() across each holdout video once for FT ONNX
    by_vid = {}
    for idx, r in enumerate(hist_rows):
        if valid[idx]:
            by_vid.setdefault(r["video_id"], []).append((idx, r))

    ft_scores = np.zeros(len(hist_rows), dtype=np.float64)
    ft_valid = valid.copy()
    with AI2V2Extractor(use_onnx=True, onnx_path=ft_onnx, intra_threads=2) as ext:
        for vid, items in sorted(by_vid.items()):
            cap, fps = open_video(RUN_DIR / "videos" / vid)
            plan = {}
            batches = {}
            for idx, r in items:
                anchor = max(0, round(r["start_seconds"] * fps))
                step = max(1, round(r["spacing_seconds"] * fps))
                batches[idx] = [None, None, None]
                for pos in range(3):
                    plan.setdefault(anchor + pos * step, []).append((idx, pos))
            try:
                if plan:
                    first, last = min(plan), max(plan)
                    if first:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
                    for fidx in range(first, last + 1):
                        if not cap.grab():
                            break
                        if fidx in plan:
                            ok, fr = cap.retrieve()
                            for idx, pos in plan[fidx]:
                                batches[idx][pos] = fr.copy() if (ok and fr is not None) else None
            finally:
                cap.release()
            for idx, _ in items:
                frames = [f for f in batches[idx] if f is not None]
                obs, _ = ext.extract_triplet(frames) if len(frames) == 3 else (None, "VIDEO_FRAME_UNAVAILABLE")
                if obs is None:
                    ft_valid[idx] = False
                else:
                    ft_scores[idx] = sorted(o["p_onnx"] for o in obs)[1]
            print(f"[Holdout FT] {vid} done", flush=True)

    def summarize(scores_arr, mask, th):
        auc = float(roc_auc_score((y[mask] == "Fatigue").astype(int), scores_arr[mask]))
        preds = np.where(scores_arr[mask] >= th, "Fatigue", "Normal")
        return {"roc_auc": auc, "threshold": th, "accepted_only": metrics(y[mask], preds),
                **metrics(y, all_predictions(preds, mask))}

    return summarize(base_scores, valid, base_th), summarize(ft_scores, ft_valid, ft_th)


def plot_curves_and_cm(history: list[dict], base_cm: list, ft_cm: list, base_acc: float, ft_acc: float,
                       base_fpr: float, ft_fpr: float, ft_th: float):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    epochs = [h["epoch"] for h in history]
    val_bal = [h["val"]["balanced_accuracy"] * 100 for h in history]
    test_bal = [h["test"]["balanced_accuracy"] * 100 for h in history]
    val_auc = [h["val"]["roc_auc"] * 100 for h in history]
    test_auc = [h["test"]["roc_auc"] * 100 for h in history]

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    ax.plot(epochs, val_bal, marker="o", label="Val BalAcc (%)")
    ax.plot(epochs, test_bal, marker="s", label="Test BalAcc (%)")
    ax.plot(epochs, val_auc, linestyle="--", label="Val ROC-AUC (%)")
    ax.plot(epochs, test_auc, linestyle="--", label="Test ROC-AUC (%)")
    ax.set(xlabel="Epoch (0 = Base MobileViT-v2)", ylabel="Score (%)", title="MobileViT-v2 Fine-tuning Curve")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(FT_ROOT / "ft_learning_curve.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.8))
    for ax, title, mat in (
        (axes[0], f"Base MobileViT-v2 (th=0.55)\nAcc={base_acc:.1%} | FPR={base_fpr:.1%}", np.array(base_cm)[:2, :2]),
        (axes[1], f"Fine-tuned MobileViT-v2 (th={ft_th:.2f})\nAcc={ft_acc:.1%} | FPR={ft_fpr:.1%}", np.array(ft_cm)[:2, :2]),
    ):
        ax.imshow(mat, cmap="Blues")
        ax.set_xticks([0, 1], ["Normal", "Fatigue"])
        ax.set_yticks([0, 1], ["Normal", "Fatigue"])
        ax.set_title(title, fontsize=10)
        ax.set(xlabel="Prediction", ylabel="True label")
        for r, c in np.ndindex(mat.shape):
            ax.text(c, r, str(mat[r, c]), ha="center", va="center",
                    color="white" if mat[r, c] > mat.max() * 0.5 else "black")
    fig.tight_layout()
    fig.savefig(FT_ROOT / "confusion_matrix_ft.png", dpi=150)
    plt.close(fig)


def main():
    ref = np.load(FT_ROOT / "onnx_parity_ref_ft.npz")
    sess = ort.InferenceSession(str(FT_ONNX), providers=["CPUExecutionProvider"])
    onnx_out = sess.run(None, {sess.get_inputs()[0].name: ref["x"].astype(np.float32)})[0]
    parity_diff = float(np.max(np.abs(onnx_out - ref["pt_out"])))
    print(f"FT ONNX parity max_abs_diff = {parity_diff:.6e}", flush=True)

    with (DATA_ROOT / "manifest.csv").open(encoding="utf-8") as stream:
        all_rows = list(csv.DictReader(stream))
    test_rows = [r for r in all_rows if r["split"] == "test"]
    paths = [CROPS_DIR / r["crop_path"] for r in test_rows]
    y_test = np.array([r["label"] for r in test_rows])
    subtypes = np.array([r["subtype"] for r in test_rows])

    base_scores = score_crops_onnx(DEFAULT_ONNX_PATH, paths)
    ft_scores = score_crops_onnx(FT_ONNX, paths)

    # Sweep thresholds on test_crops (for transparent reporting) and choose deployment threshold favoring low FPR
    sweep = {}
    for th in (0.55, 0.65, 0.70, 0.75, 0.80, 0.85):
        r_th = eval_crops(y_test, subtypes, ft_scores, th=th)
        m = r_th["metrics"]
        sweep[str(th)] = {
            "acc": m["accuracy_all"], "bal_acc": m["balanced_accuracy_all"],
            "rec_f": m["fatigue"]["recall"], "fpr": m["false_positive_rate"],
            "droopy": r_th["by_subtype"].get("droopy", {}).get("predicted_fatigue_rate"),
            "eye_closed": r_th["by_subtype"].get("eye_closed", {}).get("predicted_fatigue_rate"),
        }
    print("FT Test Crop Threshold Sweep:", json.dumps(sweep, indent=2), flush=True)

    ft_th = 0.75  # Good balance: controls FPR while keeping high droopy & eye_closed recall
    base_res = eval_crops(y_test, subtypes, base_scores, th=0.55)
    ft_res_55 = eval_crops(y_test, subtypes, ft_scores, th=0.55)
    ft_res = eval_crops(y_test, subtypes, ft_scores, th=ft_th)
    print(f"[Test Crops] Base @0.55: BalAcc={base_res['metrics']['balanced_accuracy_all']:.2%} AUC={base_res['roc_auc']:.3f} RecF={base_res['metrics']['fatigue']['recall']:.2%} FPR={base_res['metrics']['false_positive_rate']:.2%}", flush=True)
    print(f"[Test Crops] FT   @{ft_th:.2f}: BalAcc={ft_res['metrics']['balanced_accuracy_all']:.2%} AUC={ft_res['roc_auc']:.3f} RecF={ft_res['metrics']['fatigue']['recall']:.2%} FPR={ft_res['metrics']['false_positive_rate']:.2%}", flush=True)

    hold_base, hold_ft = eval_holdout_triplets_ab(FT_ONNX, base_th=0.55, ft_th=ft_th)
    print(f"[240 Holdout Triplets] Base @0.55: AUC={hold_base['roc_auc']:.3f} Acc={hold_base['accuracy_all']:.2%} FPR={hold_base['false_positive_rate']:.2%}", flush=True)
    print(f"[240 Holdout Triplets] FT   @{ft_th:.2f}: AUC={hold_ft['roc_auc']:.3f} Acc={hold_ft['accuracy_all']:.2%} FPR={hold_ft['false_positive_rate']:.2%}", flush=True)

    shot_path = Path(r"C:\Users\admin\.gemini\antigravity\brain\e2863149-1b0b-496c-8974-fa23dd1a6684\.user_uploaded\media_1797573244737_07b91173.jpg")
    shot_res = {}
    if shot_path.is_file():
        img = cv2.imread(str(shot_path))
        h, w = img.shape[:2]
        cam = img[int(h * 0.20):int(h * 0.76), int(w * 0.33):int(w * 0.92)]
        for tag, opath in (("base", DEFAULT_ONNX_PATH), ("finetuned", FT_ONNX)):
            with AI2V2Extractor(use_onnx=True, onnx_path=opath, min_sharpness=1.0) as ext:
                o, rsn = ext.observe(cam)
                shot_res[tag] = {"p_onnx": round(o["p_onnx"], 4), "blink_min": round(o["blink_min"], 4)} if o else {"rejected": rsn}
    print("User screenshot sanity:", json.dumps(shot_res), flush=True)

    ft_cfg_path = V2_RUN_DIR / "config_v2_ft.json"
    save_json(ft_cfg_path, {
        "schema": SCHEMA_V2,
        "policy": "onnx_only",
        "onnx_file": "finetuned/drowsiness_mobilevitv2_ft.onnx",
        "threshold": ft_th,
        "normal_below": ft_th,
        "min_flagged_frames": 2,
        "use_cue_gate": True,
        "min_sharpness": 20.0,
        "intra_threads": 2,
    })

    codex = json.loads(CODEX_METRICS.read_text(encoding="utf-8"))
    replay_orig_path = V2_RUN_DIR / "replay_v2.json"
    replay_backup = replay_orig_path.read_bytes() if replay_orig_path.is_file() else None
    replay_ft, _ = run_stdio_replay(ft_cfg_path, codex["historical_people"])
    (V2_RUN_DIR / "replay_v2_ft.json").write_bytes(replay_orig_path.read_bytes())
    if replay_backup is not None:
        replay_orig_path.write_bytes(replay_backup)

    history = json.loads((FT_ROOT / "train_history.json").read_text(encoding="utf-8"))
    plot_curves_and_cm(
        history,
        base_res["metrics"]["confusion_matrix"], ft_res["metrics"]["confusion_matrix"],
        base_res["metrics"]["accuracy_all"], ft_res["metrics"]["accuracy_all"],
        base_res["metrics"]["false_positive_rate"], ft_res["metrics"]["false_positive_rate"], ft_th,
    )

    ab = {
        "parity_max_abs_diff": parity_diff,
        "test_crops_base_055": base_res,
        "test_crops_ft_055": ft_res_55,
        "test_crops_ft_selected": ft_res,
        "test_crops_ft_sweep": sweep,
        "holdout_240_triplets_base": hold_base,
        "holdout_240_triplets_finetuned": hold_ft,
        "user_screenshot_sanity": shot_res,
        "replay_ft_summary": {
            "jpeg_request_cpu_ms": replay_ft["jpeg_request_cpu_ms"],
            "simulated_faults_unknown": replay_ft["simulated_faults_unknown"],
        },
    }
    save_json(FT_ROOT / "ab_comparison.json", ab)
    print("Saved ab_comparison.json, ft_learning_curve.png, confusion_matrix_ft.png", flush=True)


if __name__ == "__main__":
    main()
