from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluation.runner import load_finetuned_checkpoint, _read_blob
from src.utils.io import read_jsonl, sha256_file, write_json_atomic

TOLERANCE = {
    "raw_max_absolute_error": 1e-4,
    "raw_relative_l2_error": 1e-4,
    "raw_cosine_minimum": 0.99999,
    "normalized_max_absolute_error": 1e-4,
    "normalized_cosine_minimum": 0.99999,
}


def verify_images(checkpoint_path: Path, onnx_path: Path, manifest_path: Path,
                  image_root: Path, output_path: Path, sample_count: int = 6) -> dict:
    for path in (checkpoint_path, onnx_path, manifest_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    rows = read_jsonl(manifest_path)
    selected = []
    for role in ("gallery", "probe", "unknown_probe"):
        candidate = next((row for row in rows if row.get("role") == role), None)
        if candidate and candidate not in selected:
            selected.append(candidate)
    for row in rows:
        if len(selected) >= sample_count:
            break
        if row.get("role") in {"probe", "unknown_probe"} and row not in selected:
            selected.append(row)
    if len(selected) < 3:
        raise ValueError("Validation manifest must provide gallery, known-probe and unknown-probe images")
    selected = selected[:sample_count]

    model, checkpoint = load_finetuned_checkpoint(checkpoint_path, device="cpu")
    model = model.cpu().eval()
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    rows_result = []
    raw_differences = []
    relative_errors = []
    raw_cosines = []
    normalized_differences = []
    normalized_cosines = []
    for row in selected:
        relative = str(row["path"])
        pure = Path(relative)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"Unsafe validation path: {relative}")
        image_path = (image_root / pure).resolve()
        if image_root.resolve() not in image_path.parents:
            raise ValueError(f"Validation path escapes image root: {relative}")
        blob = _read_blob(image_path, row.get("processed_sha256"))
        ort_output = np.asarray(session.run(None, {input_name: blob})[0], dtype=np.float32)
        with torch.inference_mode():
            torch_output = model(torch.from_numpy(blob)).cpu().numpy().astype(np.float32)
        if ort_output.shape != (1, 512) or torch_output.shape != (1, 512):
            raise ValueError(f"Embedding contract mismatch for {relative}: ONNX={ort_output.shape}, torch={torch_output.shape}")
        if not np.isfinite(ort_output).all() or not np.isfinite(torch_output).all():
            raise FloatingPointError(f"Non-finite embedding for {relative}")
        difference = np.abs(ort_output - torch_output)
        absolute = float(difference.max())
        relative_l2 = float(np.linalg.norm(ort_output - torch_output) /
                            max(float(np.linalg.norm(ort_output)), 1e-12))
        cosine = float(np.dot(ort_output.reshape(-1), torch_output.reshape(-1)) /
                       max(float(np.linalg.norm(ort_output) * np.linalg.norm(torch_output)), 1e-12))
        ort_norm = ort_output / max(float(np.linalg.norm(ort_output)), 1e-12)
        torch_norm = torch_output / max(float(np.linalg.norm(torch_output)), 1e-12)
        normalized_abs = float(np.abs(ort_norm - torch_norm).max())
        normalized_cosine = float(np.dot(ort_norm.reshape(-1), torch_norm.reshape(-1)))
        raw_differences.append(absolute)
        relative_errors.append(relative_l2)
        raw_cosines.append(cosine)
        normalized_differences.append(normalized_abs)
        normalized_cosines.append(normalized_cosine)
        rows_result.append({
            "path": relative, "identity": row["identity"], "role": row["role"],
            "image_sha256": sha256_file(image_path), "raw_max_absolute_error": absolute,
            "raw_relative_l2_error": relative_l2, "raw_cosine": cosine,
            "normalized_max_absolute_error": normalized_abs,
            "normalized_cosine": normalized_cosine,
        })
    observed = {
        "raw_max_absolute_error": max(raw_differences),
        "raw_relative_l2_error": max(relative_errors),
        "raw_cosine_minimum": min(raw_cosines),
        "normalized_max_absolute_error": max(normalized_differences),
        "normalized_cosine_minimum": min(normalized_cosines),
    }
    checks = {
        "raw_max_absolute_error": observed["raw_max_absolute_error"] <= TOLERANCE["raw_max_absolute_error"],
        "raw_relative_l2_error": observed["raw_relative_l2_error"] <= TOLERANCE["raw_relative_l2_error"],
        "raw_cosine_minimum": observed["raw_cosine_minimum"] >= TOLERANCE["raw_cosine_minimum"],
        "normalized_max_absolute_error": observed["normalized_max_absolute_error"] <= TOLERANCE["normalized_max_absolute_error"],
        "normalized_cosine_minimum": observed["normalized_cosine_minimum"] >= TOLERANCE["normalized_cosine_minimum"],
    }
    result = {
        "state": "REAL_IMAGE_ONNX_PARITY_VERIFIED" if all(checks.values()) else "REAL_IMAGE_ONNX_PARITY_FAILED",
        "checkpoint_path": str(checkpoint_path.resolve()),
        "checkpoint_sha256": sha256_file(checkpoint_path),
        "checkpoint_source_buffalo_sha256": checkpoint.get("source_onnx_sha256"),
        "onnx_path": str(onnx_path.resolve()), "onnx_sha256": sha256_file(onnx_path),
        "validation_manifest_path": str(manifest_path.resolve()),
        "validation_manifest_sha256": sha256_file(manifest_path),
        "backend": "PyTorch CPU vs ONNX Runtime CPU",
        "preprocess": "cv2.imread BGR; cv2.dnn.blobFromImage scale=1/127.5, mean=127.5, size=112x112, swapRB=True; float32 NCHW",
        "input_shape": ["batch", 3, 112, 112], "output_shape": ["batch", 512],
        "sample_count": len(rows_result), "tolerance_declared_before_run": TOLERANCE,
        "observed_maxima_or_minima": observed, "checks": checks, "samples": rows_result,
        "recognition_quality_evaluated": False,
    }
    if output_path.exists():
        raise FileExistsError(f"Preserving existing parity report: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(output_path, result)
    if not all(checks.values()):
        raise RuntimeError(f"ONNX/PyTorch parity failed on real images: {checks}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a fine-tuned ONNX model against real aligned validation crops")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--onnx", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=ROOT/"dataset/digiface/splits/validation.jsonl")
    parser.add_argument("--image-root", type=Path, default=ROOT/"dataset/digiface/processed_320")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=6)
    args = parser.parse_args()
    result = verify_images(args.checkpoint.resolve(), args.onnx.resolve(), args.manifest.resolve(),
                           args.image_root.resolve(), args.output.resolve(), args.samples)
    print(json.dumps({"state":result["state"], "sample_count":result["sample_count"],
                      "observed":result["observed_maxima_or_minima"], "checks":result["checks"],
                      "output":str(args.output.resolve())},ensure_ascii=False,indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
