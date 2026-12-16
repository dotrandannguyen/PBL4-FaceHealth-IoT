from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.model.arcface import ArcFaceHead
from src.model.weights import compare_onnx_torch, import_buffalo_l_onnx


TOLERANCE = {
    "raw_max_absolute_error": 1e-4,
    "raw_relative_l2_error": 1e-4,
    "raw_cosine_minimum": 0.99999,
    "normalized_max_absolute_error": 1e-4,
    "normalized_cosine_minimum": 0.99999,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def graph_metadata(path: Path) -> dict:
    model = onnx.load(str(path), load_external_data=True)
    onnx.checker.check_model(model)
    graph = model.graph

    def shape(value_info):
        return [dim.dim_value if dim.dim_value else (dim.dim_param or "?")
                for dim in value_info.type.tensor_type.shape.dim]

    initializers = list(graph.initializer)
    return {
        "onnx_ir_version": model.ir_version,
        "opsets": [{"domain": item.domain, "version": item.version}
                   for item in model.opset_import],
        "inputs": [{"name": item.name, "shape": shape(item)} for item in graph.input],
        "outputs": [{"name": item.name, "shape": shape(item)} for item in graph.output],
        "node_count": len(graph.node),
        "operator_counts": {
            kind: sum(node.op_type == kind for node in graph.node)
            for kind in sorted({node.op_type for node in graph.node})
        },
        "initializer_count": len(initializers),
        "initializer_elements_including_batchnorm_buffers": sum(
            int(np.prod(item.dims, dtype=np.int64)) for item in initializers),
        "all_initializer_values_finite": all(
            np.isfinite(onnx.numpy_helper.to_array(item)).all() for item in initializers),
    }


def gradient_update_check(model: torch.nn.Module) -> dict:
    torch.manual_seed(41)
    model = model.cpu().train()
    head = ArcFaceHead(512, 3)
    optimizer = torch.optim.SGD(
        [parameter for parameter in model.parameters() if parameter.requires_grad]
        + list(head.parameters()), lr=1e-4)
    before = model.layer4[2].conv2.weight.detach().clone()
    x = torch.rand(2, 3, 112, 112) * 2.0 - 1.0
    labels = torch.tensor([0, 1], dtype=torch.long)
    optimizer.zero_grad(set_to_none=True)
    embeddings = model(x)
    loss = F.cross_entropy(head(embeddings, labels), labels)
    if not torch.isfinite(loss):
        raise RuntimeError("Synthetic technical gradient check produced non-finite loss")
    loss.backward()
    gradients = [parameter.grad for parameter in model.parameters() if parameter.requires_grad]
    if any(gradient is not None and not torch.isfinite(gradient).all() for gradient in gradients):
        raise RuntimeError("Non-finite backbone gradient in technical check")
    grad_abs = sum(float(gradient.abs().sum()) for gradient in gradients if gradient is not None)
    if not np.isfinite(grad_abs) or grad_abs <= 0:
        raise RuntimeError("Backbone did not receive a finite nonzero gradient")
    optimizer.step()
    delta = float((model.layer4[2].conv2.weight.detach() - before).abs().max())
    if delta <= 0:
        raise RuntimeError("Optimizer step did not change the selected backbone parameter")
    return {
        "technical_synthetic_data_only": True,
        "loss_finite": True,
        "backbone_gradient_finite": True,
        "backbone_gradient_absolute_sum": grad_abs,
        "selected_parameter_max_absolute_change": delta,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and numerically verify local Buffalo L weights")
    parser.add_argument("--weights", type=Path,
                        default=ROOT / "models/original/buffalo_l/w600k_r50.onnx")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "reports/02_weight_compatibility.json")
    args = parser.parse_args()
    weights = args.weights.resolve()
    if not weights.is_file():
        raise SystemExit(f"Buffalo L recognition weights do not exist: {weights}")
    torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
    graph = graph_metadata(weights)
    input_shape = graph["inputs"][0]["shape"] if len(graph["inputs"]) == 1 else None
    if input_shape != ["None", 3, 112, 112] or graph["outputs"][0]["shape"] != [1, 512]:
        raise SystemExit(f"Unexpected ONNX input/output contract: {input_shape}, {graph['outputs']}")
    backbone, mapping = import_buffalo_l_onnx(weights)
    parity = compare_onnx_torch(weights, backbone)
    gradient = gradient_update_check(backbone)
    passed = (
        parity["max_raw_abs"] <= TOLERANCE["raw_max_absolute_error"]
        and parity["max_raw_relative_l2"] <= TOLERANCE["raw_relative_l2_error"]
        and parity["min_raw_cosine"] >= TOLERANCE["raw_cosine_minimum"]
        and parity["max_normalized_abs"] <= TOLERANCE["normalized_max_absolute_error"]
        and parity["min_normalized_cosine"] >= TOLERANCE["normalized_cosine_minimum"]
        and mapping["mapped_initializers"] == mapping["onnx_initializers"]
        and graph["all_initializer_values_finite"]
        and gradient["selected_parameter_max_absolute_change"] > 0
    )
    result = {
        "state": "VERIFIED" if passed else "BLOCKED",
        "scope": "Buffalo L w600k_r50.onnx -> differentiable folded IResNet-50 numerical equivalence",
        "weights_path": str(weights),
        "weights_sha256": sha256(weights),
        "weights_bytes": weights.stat().st_size,
        "model_graph": graph,
        "mapping": mapping,
        "parity_tolerance_declared_before_run": TOLERANCE,
        "parity": parity,
        "gradient_update_check": gradient,
        "parity_inputs": "Five seeded, finite NCHW float32 tensors in the model's [-1,1] input range; technical graph test only, not identity or accuracy evaluation.",
        "runtime": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "onnx": onnx.__version__,
            "onnxruntime": ort.__version__,
            "onnxruntime_providers": ort.get_available_providers(),
            "device": "CPU",
            "cuda_available": torch.cuda.is_available(),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
