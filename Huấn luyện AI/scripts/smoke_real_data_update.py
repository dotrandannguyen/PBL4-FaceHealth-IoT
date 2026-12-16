from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from src.utils.io import read_jsonl, write_json_atomic, sha256_file
from src.model.arcface import ArcFaceHead
from src.model.weights import import_buffalo_l_onnx
from src.training.train import configure_trainable_layers
OUTPUT = ROOT / 'results/metrics/digiface_cpu_real_update_smoke.json'


def load_real_batch(rows: list[dict], image_root: Path) -> tuple[torch.Tensor, list[str], list[str]]:
    images, identities, paths = [], [], []
    for row in rows:
        identity = str(row['identity'])
        relative = str(row['path'])
        image_path = (image_root / relative).resolve()
        if image_root.resolve() not in image_path.parents or not image_path.is_file():
            raise FileNotFoundError(f'Processed image missing or outside dataset root: {relative}')
        expected_hash = row.get('processed_sha256')
        if expected_hash and sha256_file(image_path) != expected_hash:
            raise ValueError(f'Processed crop hash mismatch: {relative}')
        with Image.open(image_path) as source:
            image = source.convert('RGB')
        if image.size != (112, 112):
            raise ValueError(f'Expected 112x112 crop: {relative} has {image.size}')
        array = np.asarray(image, dtype=np.float32)
        array = (array - 127.5) / 127.5
        images.append(torch.from_numpy(np.ascontiguousarray(array.transpose(2, 0, 1))))
        identities.append(identity)
        paths.append(relative)
    if len(set(identities)) < 2:
        raise ValueError('Real-data update smoke requires two different training identities')
    return torch.stack(images), identities, paths


def run() -> dict:
    if OUTPUT.exists():
        raise FileExistsError(f'Preserving existing smoke report: {OUTPUT}')
    split_root = ROOT / 'dataset/digiface/splits'
    summary_path = split_root / 'split_summary.json'
    train_path = split_root / 'train.jsonl'
    labels_path = split_root / 'labels.json'
    for path in (summary_path, train_path, labels_path):
        if not path.is_file():
            raise FileNotFoundError(f'Real DigiFace train split is not ready: {path}')
    split_summary = json.loads(summary_path.read_text(encoding='utf-8'))
    if split_summary.get('state') not in {'READY', 'READY_WITH_WARNINGS'}:
        raise ValueError(f'Unexpected split state: {split_summary.get("state")}')
    labels = json.loads(labels_path.read_text(encoding='utf-8'))
    rows = read_jsonl(train_path)
    by_identity: dict[str, dict] = {}
    for row in rows:
        identity = str(row.get('identity') or '')
        if identity in labels:
            by_identity.setdefault(identity, row)
    chosen_ids = sorted(by_identity)[:2]
    if len(chosen_ids) != 2:
        raise ValueError(f'Need at least two real training identities; found {len(chosen_ids)}')
    chosen = [by_identity[identity] for identity in chosen_ids]
    image_root = ROOT / 'dataset/digiface/processed_320'
    batch, identities, paths = load_real_batch(chosen, image_root)
    target = torch.tensor([0, 1], dtype=torch.long)

    weights = ROOT / 'models/original/buffalo_l/w600k_r50.onnx'
    compatibility_path = ROOT / 'reports/02_weight_compatibility.json'
    compatibility = json.loads(compatibility_path.read_text(encoding='utf-8'))
    weights_hash = sha256_file(weights)
    if compatibility.get('state') != 'VERIFIED' or compatibility.get('weights_sha256') != weights_hash:
        raise RuntimeError('Fine-tuning smoke blocked: Buffalo ONNX weights do not match verified report')

    torch.set_num_threads(2)
    device = torch.device('cpu')
    model, import_metadata = import_buffalo_l_onnx(weights)
    trainable_names = configure_trainable_layers(model, 'partial', 'layer4')
    model.to(device).train()
    for module in model.modules():
        if isinstance(module, torch.nn.modules.batchnorm._BatchNorm) and not any(
            parameter.requires_grad for parameter in module.parameters(recurse=False)
        ):
            module.eval()
    head = ArcFaceHead(512, 2, scale=64.0, margin=0.5).to(device).train()
    parameters = [parameter for parameter in model.parameters() if parameter.requires_grad] + list(head.parameters())
    optimizer = torch.optim.AdamW(parameters, lr=1e-5, weight_decay=5e-4)
    baseline = {name: parameter.detach().clone() for name, parameter in model.named_parameters()
                if parameter.requires_grad}

    optimizer.zero_grad(set_to_none=True)
    embeddings = model(batch.to(device))
    if embeddings.shape != (2, 512) or not torch.isfinite(embeddings).all():
        raise ValueError(f'Unexpected real-data embedding output: {tuple(embeddings.shape)}')
    loss = F.cross_entropy(head(embeddings, target), target)
    if not torch.isfinite(loss):
        raise FloatingPointError(f'ArcFace loss is not finite: {loss.item()}')
    loss.backward()
    gradient_tensors = 0
    for name, parameter in model.named_parameters():
        if parameter.requires_grad and parameter.grad is not None:
            if not torch.isfinite(parameter.grad).all():
                raise FloatingPointError(f'Non-finite gradient: {name}')
            gradient_tensors += 1
    if gradient_tensors == 0:
        raise RuntimeError('No ResNet50 gradients were produced')
    optimizer.step()

    changed = 0
    abs_delta_sum = 0.0
    max_delta = 0.0
    for name, parameter in model.named_parameters():
        if name not in baseline:
            continue
        delta = (parameter.detach() - baseline[name]).abs()
        if torch.any(delta != 0):
            changed += 1
            abs_delta_sum += float(delta.sum())
            max_delta = max(max_delta, float(delta.max()))
    if changed == 0 or max_delta <= 0:
        raise RuntimeError('The ResNet50 parameters did not change after optimizer.step()')

    result = {
        'state': 'CPU_REAL_DATA_UPDATE_VERIFIED',
        'experiment_type': 'one-batch technical smoke only; not a completed training experiment',
        'dataset': 'Microsoft DigiFace-1M P1; accepted R-UDA non-commercial academic scope',
        'device': 'cpu', 'cuda_available': bool(torch.cuda.is_available()),
        'torch_version': torch.__version__, 'cpu_threads': torch.get_num_threads(),
        'real_processed_images': len(paths), 'identities': identities,
        'processed_paths': paths, 'input_shape_nchw': list(batch.shape),
        'pixel_pipeline': 'processed RGB crop, float32, (pixel-127.5)/127.5',
        'embedding_shape': list(embeddings.shape),
        'arcface_loss': float(loss.detach()), 'optimizer': 'AdamW, lr=1e-5, weight_decay=5e-4',
        'optimizer_steps': 1, 'gradient_tensors': gradient_tensors,
        'trainable_layers': 'layer4 and configured embedding projection/BN parameters',
        'changed_backbone_parameter_tensors': changed,
        'trainable_backbone_parameter_tensors': len(baseline),
        'total_absolute_parameter_delta': abs_delta_sum,
        'max_absolute_parameter_delta': max_delta,
        'buffalo_weight_sha256': weights_hash,
        'weight_import_metadata': import_metadata,
        'checkpoint_saved': False, 'full_training_completed': False,
        'recognition_metrics_evaluated': False,
        'limitation': 'One real-data optimizer step proves gradient/update plumbing only; it is not evidence of improved recognition or generalization.',
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(OUTPUT, result)
    return result


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
