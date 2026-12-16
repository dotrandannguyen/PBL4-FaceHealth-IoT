from __future__ import annotations

import json
import inspect
from pathlib import Path

import numpy as np
import onnx
import torch

from src.evaluation.runner import load_finetuned_checkpoint
from src.model.weights import compare_onnx_torch
from src.utils.io import sha256_file, write_json_atomic


TOLERANCE = {
    "raw_max_absolute_error": 1e-4,
    "raw_relative_l2_error": 1e-4,
    "raw_cosine_minimum": 0.99999,
    "normalized_max_absolute_error": 1e-4,
    "normalized_cosine_minimum": 0.99999,
}


def export_finetuned(checkpoint_path: str | Path, output_path: str | Path,
                     report_path: str | Path, device: str = "cpu") -> dict:
    project_root = Path(__file__).resolve().parents[2]
    checkpoint_path = Path(checkpoint_path).resolve()
    output_path = Path(output_path).resolve()
    report_path = Path(report_path).resolve()
    for label, path in (("checkpoint", checkpoint_path), ("ONNX output", output_path), ("export report", report_path)):
        if project_root not in path.parents:
            raise ValueError(f"{label} path must remain inside the training project: {path}")
    if output_path.exists() or report_path.exists():
        raise FileExistsError("Export output or report already exists; preserving all existing artifacts")
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Fine-tuned checkpoint not found: {checkpoint_path}")
    model, checkpoint = load_finetuned_checkpoint(checkpoint_path, device=device)
    model.eval()
    example = torch.zeros(1, 3, 112, 112, device=device, dtype=torch.float32)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    export_kwargs = {
        "export_params": True, "opset_version": 11, "do_constant_folding": True,
        "input_names": ["input"], "output_names": ["embedding"],
        "dynamic_axes": {"input": {0: "batch"}, "embedding": {0: "batch"}},
    }
    # PyTorch 2.9+ defaults to the newer dynamo exporter. Keep the tested legacy path
    # explicit there, while retaining compatibility with older local PyTorch releases.
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        export_kwargs["dynamo"] = False
    torch.onnx.export(model, example, str(output_path), **export_kwargs)
    exported = onnx.load(str(output_path), load_external_data=True)
    onnx.checker.check_model(exported)
    input_shape = [dim.dim_value if dim.dim_value else (dim.dim_param or "?")
                   for dim in exported.graph.input[0].type.tensor_type.shape.dim]
    output_shape = [dim.dim_value if dim.dim_value else (dim.dim_param or "?")
                    for dim in exported.graph.output[0].type.tensor_type.shape.dim]
    if input_shape != ["batch", 3, 112, 112] or output_shape != ["batch", 512]:
        raise ValueError(f"Exported ONNX has an unexpected input/output contract: {input_shape}, {output_shape}")
    parity = compare_onnx_torch(output_path, model.cpu())
    checks = {
        "raw_max_absolute_error": parity["max_raw_abs"] <= TOLERANCE["raw_max_absolute_error"],
        "raw_relative_l2_error": parity["max_raw_relative_l2"] <= TOLERANCE["raw_relative_l2_error"],
        "raw_cosine": parity["min_raw_cosine"] >= TOLERANCE["raw_cosine_minimum"],
        "normalized_max_absolute_error": parity["max_normalized_abs"] <= TOLERANCE["normalized_max_absolute_error"],
        "normalized_cosine": parity["min_normalized_cosine"] >= TOLERANCE["normalized_cosine_minimum"],
    }
    if not all(checks.values()):
        raise RuntimeError(f"PyTorch/ONNX export parity failed: {checks}")
    result = {
        "state": "ONNX_EXPORT_VERIFIED",
        "checkpoint_path": str(checkpoint_path),
        "checkpoint_sha256": sha256_file(checkpoint_path),
        "source_buffalo_sha256": checkpoint.get("source_onnx_sha256"),
        "output_path": str(output_path),
        "output_sha256": sha256_file(output_path),
        "output_bytes": output_path.stat().st_size,
        "input_shape": input_shape,
        "output_shape": output_shape,
        "tolerance_declared_before_export": TOLERANCE,
        "parity": parity,
        "checks": checks,
        "verification_inputs": "Five seeded normalized tensors for numerical export parity only; not an accuracy evaluation.",
        "training_only_arcface_head_exported": False,
    }
    write_json_atomic(report_path, result)
    return result
