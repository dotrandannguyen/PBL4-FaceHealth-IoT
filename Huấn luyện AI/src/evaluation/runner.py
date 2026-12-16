from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import torch

from src.evaluation.metrics import calibrate_from_open_set, evaluate_open_set
from src.model.iresnet import l2_normalize
from src.utils.io import read_jsonl, sha256_file, write_csv, write_json_atomic


def _read_blob(path: Path, expected_sha256: str | None = None) -> np.ndarray:
    if expected_sha256 and sha256_file(path) != expected_sha256:
        raise ValueError("processed_image_sha256_mismatch")
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None or image.shape[:2] != (112, 112):
        raise ValueError("image_unreadable_or_not_aligned_112")
    blob = cv2.dnn.blobFromImage(image, 1.0 / 127.5, (112, 112),
                                 (127.5, 127.5, 127.5), swapRB=True)
    return np.asarray(blob, dtype=np.float32)


def embed_rows_onnx(onnx_path: str | Path, rows: list[dict], image_root: str | Path,
                    batch_size: int = 1) -> tuple[dict[str, np.ndarray], dict]:
    path = Path(onnx_path)
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    embeddings: dict[str, np.ndarray] = {}
    failed = []
    elapsed = []
    # Buffalo L currently exposes output shape [1,512]; run one crop at a time.
    for row in rows:
        image_path = Path(image_root).resolve() / row["path"]
        try:
            blob = _read_blob(image_path, row.get("processed_sha256"))
            started = time.perf_counter()
            output = np.asarray(session.run(None, {input_name: blob})[0], dtype=np.float32)
            elapsed.append(time.perf_counter() - started)
            if output.shape != (1, 512) or not np.isfinite(output).all():
                raise ValueError("invalid_embedding_output")
            vector = output[0]
            norm = float(np.linalg.norm(vector))
            if norm <= 1e-12:
                raise ValueError("zero_embedding_norm")
            embeddings[str(row["path"])] = vector / norm
        except Exception as exc:
            failed.append({"path": row["path"], "reason": str(exc)})
    return embeddings, {
        "backend": "onnxruntime_cpu",
        "embedding_count": len(embeddings),
        "failure_count": len(failed),
        "failures": failed,
        "embedding_time_seconds": float(sum(elapsed)),
        "embedding_time_per_image_ms_mean": float(np.mean(elapsed) * 1000) if elapsed else None,
        "embedding_time_per_image_ms_p95": float(np.percentile(elapsed, 95) * 1000) if elapsed else None,
        "model_bytes": path.stat().st_size,
        "model_sha256": sha256_file(path),
    }


def embed_rows_torch(model: torch.nn.Module, rows: list[dict], image_root: str | Path,
                     device: str = "cpu", batch_size: int = 16) -> tuple[dict[str, np.ndarray], dict]:
    device_obj = torch.device(device)
    model = model.to(device_obj).eval()
    embeddings: dict[str, np.ndarray] = {}
    failed = []
    elapsed = []
    pending_paths = []
    pending_blobs = []

    def flush() -> None:
        if not pending_blobs:
            return
        tensor = torch.from_numpy(np.concatenate(pending_blobs, axis=0)).to(device_obj)
        started = time.perf_counter()
        with torch.inference_mode():
            vectors = l2_normalize(model(tensor)).cpu().numpy()
        duration = time.perf_counter() - started
        elapsed.extend([duration / len(pending_paths)] * len(pending_paths))
        for relative, vector in zip(pending_paths, vectors, strict=True):
            embeddings[relative] = vector.astype(np.float32, copy=False)
        pending_paths.clear()
        pending_blobs.clear()

    for row in rows:
        relative = str(row["path"])
        try:
            pending_blobs.append(_read_blob(Path(image_root).resolve() / relative, row.get("processed_sha256")))
            pending_paths.append(relative)
            if len(pending_blobs) >= batch_size:
                flush()
        except Exception as exc:
            failed.append({"path": relative, "reason": str(exc)})
    flush()
    return embeddings, {
        "backend": f"pytorch_{device_obj.type}",
        "embedding_count": len(embeddings),
        "failure_count": len(failed),
        "failures": failed,
        "embedding_time_seconds": float(sum(elapsed)),
        "embedding_time_per_image_ms_mean": float(np.mean(elapsed) * 1000) if elapsed else None,
        "embedding_time_per_image_ms_p95": float(np.percentile(elapsed, 95) * 1000) if elapsed else None,
        "model_bytes": None,
    }


def load_finetuned_checkpoint(path: str | Path, device: str = "cpu") -> tuple[torch.nn.Module, dict]:
    from src.model.iresnet import FoldedIResNet50

    try:
        checkpoint = torch.load(path, map_location=device, weights_only=False)
    except OSError as exc:
        raise OSError(f"Unable to read checkpoint {path}; check file integrity and free disk space") from exc
    if not isinstance(checkpoint, dict) or "backbone_state_dict" not in checkpoint:
        raise ValueError("Checkpoint is not a PBL4 fine-tuning checkpoint")
    model = FoldedIResNet50()
    model.load_state_dict(checkpoint["backbone_state_dict"], strict=True)
    return model.to(device).eval(), checkpoint


def evaluate_comparison(original_onnx: str | Path, finetuned_checkpoint: str | Path,
                        validation_manifest: str | Path, target_manifest: str | Path,
                        image_root: str | Path, target_far: float = 0.01,
                        target_name: str = "validation", device: str = "cpu",
                        batch_size: int = 16,
                        finetuned_onnx: str | Path | None = None) -> dict:
    validation_rows = read_jsonl(validation_manifest)
    target_rows = validation_rows if Path(target_manifest).resolve() == Path(validation_manifest).resolve() else read_jsonl(target_manifest)
    if not validation_rows or not target_rows:
        raise ValueError("Validation and target manifests must contain real images")
    model_b, checkpoint = load_finetuned_checkpoint(finetuned_checkpoint, device=device)
    results = {}

    # Each model embeds its own validation gallery and probe images.
    backend_b = "onnx" if finetuned_onnx and Path(finetuned_onnx).is_file() else "torch"
    model_paths = {"buffalo_original": Path(original_onnx),
                   "buffalo_finetuned": Path(finetuned_onnx) if backend_b == "onnx" else Path(finetuned_checkpoint)}
    for model_name, backend in (("buffalo_original", "onnx"), ("buffalo_finetuned", backend_b)):
        selected_path = model_paths[model_name]
        if backend == "onnx":
            validation_embeddings, validation_timing = embed_rows_onnx(
                selected_path, validation_rows, image_root)
        else:
            validation_embeddings, validation_timing = embed_rows_torch(
                model_b, validation_rows, image_root, device=device, batch_size=batch_size)
        threshold = calibrate_from_open_set(validation_rows, validation_embeddings, target_far)
        validation_metrics = evaluate_open_set(
            validation_rows, validation_embeddings, threshold["threshold"])

        if target_name == "validation":
            target_embeddings, target_timing = validation_embeddings, validation_timing
        elif backend == "onnx":
            target_embeddings, target_timing = embed_rows_onnx(
                selected_path, target_rows, image_root)
        else:
            target_embeddings, target_timing = embed_rows_torch(
                model_b, target_rows, image_root, device=device, batch_size=batch_size)
        started = time.perf_counter()
        target_metrics = evaluate_open_set(target_rows, target_embeddings, threshold["threshold"])
        matching_seconds = time.perf_counter() - started
        results[model_name] = {
            "validation_threshold": threshold,
            "validation_metrics": validation_metrics,
            "target_metrics": target_metrics,
            "embedding_timing": target_timing,
            "matching_seconds": matching_seconds,
            "matching_time_per_probe_ms": (matching_seconds * 1000 / target_metrics["probe_count"]
                                           if target_metrics["probe_count"] else None),
            "offline_processing_seconds": float(target_timing["embedding_time_seconds"] + matching_seconds),
            "offline_processing_time_per_probe_ms": (
                (target_timing["embedding_time_seconds"] + matching_seconds) * 1000
                / target_metrics["probe_count"] if target_metrics["probe_count"] else None),
            "checkpoint_epoch": checkpoint.get("epoch") if backend == "torch" else None,
            "checkpoint_changed_parameter_summary": checkpoint.get("parameter_change_summary") if backend == "torch" else None,
            "checkpoint_bytes": Path(finetuned_checkpoint).stat().st_size if model_name == "buffalo_finetuned" else None,
            "inference_model_path": str(selected_path.resolve()),
            "inference_model_bytes": selected_path.stat().st_size if backend == "onnx" else None,
        }
    return {
        "state": "EVALUATED",
        "target_split": target_name,
        "similarity_method": "MAX Cosine over each enrolled identity's own model-generated gallery embeddings",
        "target_far": float(target_far),
        "threshold_calibrated_on": "validation only",
        "test_used_for_selection": False,
        "models": results,
    }


def write_comparison(result: dict, output_json: str | Path, output_csv: str | Path) -> None:
    write_json_atomic(output_json, result)
    rows = []
    for name, item in result["models"].items():
        metric = item["target_metrics"]
        timing = item["embedding_timing"]
        rows.append({
            "model": name,
            "split": result["target_split"],
            "threshold": item["validation_threshold"]["threshold"],
            "known_identification_accuracy": metric["known_identification_accuracy"],
            "unknown_false_accept_rate": metric["unknown_false_accept_rate"],
            "known_false_reject_rate": metric["known_false_reject_rate"],
            "known_identity_misidentification_rate": metric["known_identity_misidentification_rate"],
            "no_decision_rate": metric["no_decision_rate"],
            "macro_precision": metric["classification_metrics"]["macro_precision"],
            "macro_recall": metric["classification_metrics"]["macro_recall"],
            "macro_f1": metric["classification_metrics"]["macro_f1"],
            "embedding_time_ms_mean": timing["embedding_time_per_image_ms_mean"],
            "matching_time_ms_per_probe": item["matching_time_per_probe_ms"],
            "inference_model_bytes": item["inference_model_bytes"],
            "checkpoint_bytes": item["checkpoint_bytes"],
        })
    write_csv(output_csv, rows)
