"""Import and verify Buffalo L ONNX weights in the trainable IResNet graph."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from .iresnet import FoldedIResNet50


def import_buffalo_l_onnx(onnx_path: str | Path) -> tuple[FoldedIResNet50, dict[str, Any]]:
    """Map every ONNX parameter into a differentiable PyTorch IResNet-50.

    Conv and BatchNorm folding is retained as bias-bearing convolutions. BatchNorm
    and PReLU weights that remain separate in the graph are mapped by graph names
    and execution order. No arbitrary PyTorch checkpoint is loaded.
    """
    try:
        import onnx
        from onnx import numpy_helper
    except ImportError as exc:
        raise RuntimeError("Install the pinned ONNX dependency before importing weights") from exc
    path = Path(onnx_path)
    if not path.is_file():
        raise FileNotFoundError(f"Buffalo L ONNX weights not found: {path}")
    graph = onnx.load(str(path), load_external_data=True).graph
    init = {item.name: np.asarray(numpy_helper.to_array(item)) for item in graph.initializer}
    model = FoldedIResNet50()
    named_modules = dict(model.named_modules())
    conv_execution: list[str] = []
    prelu_execution: list[str] = []
    hooks = []
    for name, module in named_modules.items():
        if isinstance(module, nn.Conv2d):
            hooks.append(module.register_forward_hook(
                lambda _m, _i, _o, n=name: conv_execution.append(n)))
        elif isinstance(module, nn.PReLU):
            hooks.append(module.register_forward_hook(
                lambda _m, _i, _o, n=name: prelu_execution.append(n)))
    model.eval()
    with torch.inference_mode():
        model(torch.zeros(1, 3, 112, 112))
    for hook in hooks:
        hook.remove()

    conv_nodes = [node for node in graph.node if node.op_type == "Conv"]
    prelu_nodes = [node for node in graph.node if node.op_type == "PRelu"]
    batch_norm_nodes = [node for node in graph.node if node.op_type == "BatchNormalization"]
    if len(conv_nodes) != 53 or len(conv_execution) != len(conv_nodes):
        raise ValueError(f"Expected 53 IResNet-50 convolutions; graph={len(conv_nodes)}, model={len(conv_execution)}")
    if len(prelu_nodes) != 25 or len(prelu_execution) != len(prelu_nodes):
        raise ValueError(f"Expected 25 IResNet-50 PReLUs; graph={len(prelu_nodes)}, model={len(prelu_execution)}")

    consumed: set[str] = set()
    with torch.no_grad():
        for node, module_name in zip(conv_nodes, conv_execution, strict=True):
            module = named_modules[module_name]
            if len(node.input) < 3 or node.input[1] not in init or node.input[2] not in init:
                raise ValueError(f"Conv node has no constant weight/bias: {node.name}")
            weight_name, bias_name = node.input[1], node.input[2]
            weight = torch.as_tensor(np.array(init[weight_name], copy=True), dtype=module.weight.dtype)
            bias = torch.as_tensor(np.array(init[bias_name], copy=True), dtype=module.bias.dtype)
            if weight.shape != module.weight.shape or bias.shape != module.bias.shape:
                raise ValueError(f"Conv shape mismatch for {module_name}: {tuple(weight.shape)}, {tuple(bias.shape)}")
            module.weight.copy_(weight)
            module.bias.copy_(bias)
            consumed.update((weight_name, bias_name))

        for node, module_name in zip(prelu_nodes, prelu_execution, strict=True):
            slope_name = node.input[1]
            module = named_modules[module_name]
            slope = torch.as_tensor(np.array(init[slope_name], copy=True), dtype=module.weight.dtype).reshape_as(module.weight)
            if slope.shape != module.weight.shape:
                raise ValueError(f"PReLU shape mismatch for {module_name}: {tuple(slope.shape)}")
            module.weight.copy_(slope)
            consumed.add(slope_name)

        state = model.state_dict()
        for node in batch_norm_nodes:
            if len(node.input) < 5:
                raise ValueError(f"Unexpected BatchNormalization node: {node.name}")
            keys = node.input[1:5]
            module_name = keys[0].removesuffix(".weight")
            if module_name not in named_modules or not isinstance(named_modules[module_name], nn.modules.batchnorm._BatchNorm):
                raise ValueError(f"BatchNorm cannot be mapped to official IResNet key: {keys[0]}")
            for key in keys:
                if key not in init or key not in state:
                    raise ValueError(f"Missing BatchNorm state {key}")
                value = torch.as_tensor(np.array(init[key], copy=True), dtype=state[key].dtype)
                if value.shape != state[key].shape:
                    raise ValueError(f"BatchNorm shape mismatch for {key}")
                state[key].copy_(value)
                consumed.add(key)

        gemm_nodes = [node for node in graph.node if node.op_type == "Gemm"]
        if len(gemm_nodes) != 1:
            raise ValueError(f"Expected one embedding projection Gemm, found {len(gemm_nodes)}")
        for key in ("fc.weight", "fc.bias"):
            if key not in init or key not in state or init[key].shape != tuple(state[key].shape):
                raise ValueError(f"Missing or incompatible 512D projection weight: {key}")
            state[key].copy_(torch.as_tensor(np.array(init[key], copy=True), dtype=state[key].dtype))
            consumed.add(key)
        missing = sorted(set(init) - consumed)
        if missing:
            raise ValueError(f"Unmapped ONNX initializers ({len(missing)}): {missing[:12]}")

    parameter_count = sum(parameter.numel() for parameter in model.parameters())
    return model, {
        "onnx_path": str(path.resolve()),
        "onnx_initializers": len(init),
        "onnx_initializer_elements": sum(int(np.prod(array.shape, dtype=np.int64)) for array in init.values()),
        "mapped_convolutions": len(conv_nodes),
        "mapped_prelu": len(prelu_nodes),
        "mapped_batchnorm": len(batch_norm_nodes),
        "mapped_initializers": len(consumed),
        "trainable_backbone_parameters": int(parameter_count),
        "embedding_dimensions": 512,
        "conversion": "ONNX constants -> folded IResNet-50; Conv+BN pairs stay folded as trainable Conv2d weights+biases",
    }


def run_onnx(onnx_path: str | Path, tensor: np.ndarray) -> np.ndarray:
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise RuntimeError("Install ONNX Runtime before running Buffalo L inference") from exc
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_meta = session.get_inputs()[0]
    if tuple(tensor.shape) != (1, 3, 112, 112):
        raise ValueError(f"Expected one input tensor shaped (1,3,112,112); got {tensor.shape}")
    return np.asarray(session.run(None, {input_meta.name: tensor.astype(np.float32, copy=False)})[0], dtype=np.float32)


def compare_onnx_torch(onnx_path: str | Path, model: FoldedIResNet50,
                       inputs: list[np.ndarray] | None = None) -> dict[str, Any]:
    """Compare raw and L2-normalized embeddings on several NCHW samples.

    If no samples are provided, deterministic, valid-shape normalized pixel
    tensors are generated for a numerical graph test (not an accuracy test).
    """
    if inputs is None:
        rng = np.random.default_rng(20261122)
        inputs = [rng.uniform(-1.0, 1.0, size=(1, 3, 112, 112)).astype(np.float32) for _ in range(5)]
    if len(inputs) < 3:
        raise ValueError("At least three independent input tensors are required")
    model = model.cpu().eval()
    records = []
    for index, tensor in enumerate(inputs, start=1):
        source = np.asarray(tensor, dtype=np.float32)
        onnx_raw = run_onnx(onnx_path, source)
        with torch.inference_mode():
            torch_raw = model(torch.from_numpy(source)).cpu().numpy()
        if onnx_raw.shape != (1, 512) or torch_raw.shape != onnx_raw.shape:
            raise ValueError(f"Unexpected embedding output shape for sample {index}: {onnx_raw.shape}, {torch_raw.shape}")
        onnx_norm = onnx_raw / np.maximum(np.linalg.norm(onnx_raw, axis=1, keepdims=True), 1e-12)
        torch_norm = torch_raw / np.maximum(np.linalg.norm(torch_raw, axis=1, keepdims=True), 1e-12)
        difference = torch_raw - onnx_raw
        relative_l2 = float(np.linalg.norm(difference) / max(float(np.linalg.norm(onnx_raw)), 1e-12))
        records.append({
            "sample": index,
            "raw_max_abs": float(np.max(np.abs(difference))),
            "raw_relative_l2": relative_l2,
            "raw_cosine": float(np.sum(onnx_raw * torch_raw) /
                                 max(float(np.linalg.norm(onnx_raw) * np.linalg.norm(torch_raw)), 1e-12)),
            "normalized_max_abs": float(np.max(np.abs(onnx_norm - torch_norm))),
            "normalized_cosine": float(np.sum(onnx_norm * torch_norm)),
        })
    return {
        "sample_count": len(records),
        "samples": records,
        "max_raw_abs": max(row["raw_max_abs"] for row in records),
        "max_raw_relative_l2": max(row["raw_relative_l2"] for row in records),
        "min_raw_cosine": min(row["raw_cosine"] for row in records),
        "max_normalized_abs": max(row["normalized_max_abs"] for row in records),
        "min_normalized_cosine": min(row["normalized_cosine"] for row in records),
    }
