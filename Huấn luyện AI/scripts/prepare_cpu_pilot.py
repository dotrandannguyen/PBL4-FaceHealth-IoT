from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.utils.io import read_jsonl, write_json_atomic, write_jsonl


def prepare(run_id: str, identities_count: int = 5, images_per_identity: int = 2,
            batch_size: int = 2, epochs: int = 1, learning_rate: float = 1e-5,
            seed: int = 20261124) -> dict:
    if not run_id or any(ch not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for ch in run_id):
        raise ValueError('run_id must contain only letters, digits, underscore, or hyphen')
    if identities_count < 2 or images_per_identity < 2 or batch_size < 2 or epochs < 1 or learning_rate <= 0:
        raise ValueError('Need >=2 identities/images/batch, >=1 epoch, and positive learning rate')
    split_root = ROOT / 'dataset/digiface/splits'
    source_train = read_jsonl(split_root / 'train.jsonl')
    validation = read_jsonl(split_root / 'validation.jsonl')
    source_labels = json.loads((split_root / 'labels.json').read_text(encoding='utf-8'))
    source_summary = json.loads((split_root / 'split_summary.json').read_text(encoding='utf-8'))
    if source_summary.get('identity_overlap') is not False:
        raise ValueError('Source split does not certify identity-disjoint roles')

    grouped: dict[str, list[dict]] = {}
    for row in source_train:
        identity = str(row.get('identity') or '')
        if identity not in source_labels:
            raise ValueError(f'Train manifest identity is missing from source labels: {identity}')
        grouped.setdefault(identity, []).append(row)
    eligible = sorted(identity for identity, rows in grouped.items() if len(rows) >= images_per_identity)
    if len(eligible) < identities_count:
        raise ValueError(f'Need {identities_count} train identities with {images_per_identity} images; found {len(eligible)}')
    val_ids = {str(row['identity']) for row in validation}
    rng = random.Random(seed)
    selected_ids = sorted(rng.sample(eligible, identities_count))
    if set(selected_ids) & val_ids:
        raise ValueError('Identity leakage between CPU pilot train subset and validation')

    labels = {identity: index for index, identity in enumerate(selected_ids)}
    train_rows = []
    for identity in selected_ids:
        candidates = sorted(grouped[identity], key=lambda row: str(row['path']))
        rng.shuffle(candidates)
        for row in candidates[:images_per_identity]:
            train_rows.append({**row, 'label': labels[identity], 'split': 'train', 'role': 'train'})
    if not train_rows or not validation:
        raise ValueError('CPU pilot train subset and original validation must both be non-empty')
    if {row['path'] for row in train_rows} & {row['path'] for row in validation}:
        raise ValueError('Image path leakage between CPU pilot train subset and validation')
    train_hashes = {row['sha256'] for row in train_rows}
    val_hashes = {row['sha256'] for row in validation}
    if train_hashes & val_hashes:
        raise ValueError('Exact-image hash leakage between CPU pilot train subset and validation')

    split_out = ROOT / 'dataset/digiface/splits_cpu_pilot' / run_id
    train_config_path = ROOT / 'configs' / f'{run_id}_train.yaml'
    eval_config_path = ROOT / 'configs' / f'{run_id}_evaluation.yaml'
    for path in (split_out, train_config_path, eval_config_path):
        if path.exists():
            raise FileExistsError(f'Existing CPU pilot output is preserved: {path}')
    split_out.mkdir(parents=True, exist_ok=False)
    write_jsonl(split_out / 'train.jsonl', train_rows)
    write_jsonl(split_out / 'validation.jsonl', validation)
    write_json_atomic(split_out / 'labels.json', labels)
    pilot_summary = {
        'state': 'READY_WITH_WARNINGS', 'dataset': source_summary.get('dataset'),
        'seed': seed, 'pilot_subset': True, 'validation_only_pilot': True,
        'source_split_summary': str((split_root / 'split_summary.json').resolve()),
        'train_identity_count': len(selected_ids), 'train_image_count': len(train_rows),
        'validation_row_count': len(validation),
        'train_identity_ids': selected_ids,
        'identity_overlap': False, 'image_path_overlap': False, 'exact_hash_overlap': False,
        'session_metadata_available': False, 'split_files_written': True,
        'test_manifest_included': False,
        'limitation': 'CPU technical pilot subset; test manifest is deliberately not copied or evaluated.'
    }
    write_json_atomic(split_out / 'split_summary.json', pilot_summary)

    base_train = yaml.safe_load((ROOT / 'configs/train_digiface_gpu.yaml').read_text(encoding='utf-8'))
    base_train.update({
        'device': 'cpu', 'cpu_threads': 2, 'epochs': epochs, 'batch_size': batch_size,
        'num_workers': 0, 'optimizer': 'adamw', 'learning_rate': learning_rate,
        'weight_decay': 0.0005, 'scheduler': 'cosine', 'freeze_mode': 'partial',
        'train_from': 'layer4', 'dataset_root': 'dataset/digiface/processed_320',
        'split_root': split_out.relative_to(ROOT).as_posix(),
        'checkpoint_dir': f'checkpoints/cpu_pilot/{run_id}',
        'log_dir': f'results/logs/cpu_pilot/{run_id}',
        'metric_dir': f'results/metrics/cpu_pilot/{run_id}',
        'chart_dir': f'results/charts/cpu_pilot/{run_id}',
        'validation_every_epochs': 1, 'early_stopping_patience': 0,
        'augmentation': {'horizontal_flip_probability': 0.0, 'brightness': 0.0,
                         'contrast': 0.0, 'saturation': 0.0},
        'gradient_accumulation_steps': 1, 'mixed_precision': False,
        'resume_from': None,
    })
    train_config_path.write_text(yaml.safe_dump(base_train, sort_keys=False), encoding='utf-8')

    eval_cfg = yaml.safe_load((ROOT / 'configs/evaluation_digiface.yaml').read_text(encoding='utf-8'))
    eval_cfg.update({
        'device': 'cpu', 'cpu_threads': 2, 'batch_size': batch_size,
        'split_root': 'dataset/digiface/splits',
        'dataset_root': 'dataset/digiface/processed_320',
        'finetuned_checkpoint': f'checkpoints/cpu_pilot/{run_id}/best.pt',
        'finetuned_onnx': f'models/finetuned/cpu_pilot/{run_id}/iresnet50_arcface_cpu_pilot.onnx',
        'results_dir': f'results/comparisons/cpu_pilot/{run_id}',
        'chart_dir': f'results/charts/cpu_pilot/{run_id}/comparison',
        'train_config': train_config_path.relative_to(ROOT).as_posix(),
        'test_lock': f'results/metrics/cpu_pilot/{run_id}/test_selection.lock.json',
        'export_report': f'reports/cpu_pilot_onnx_export_{run_id}.json',
    })
    eval_config_path.write_text(yaml.safe_dump(eval_cfg, sort_keys=False), encoding='utf-8')
    return {
        'state': 'CPU_PILOT_INPUTS_READY', 'run_id': run_id,
        'train_identity_count': len(selected_ids), 'train_image_count': len(train_rows),
        'validation_identity_count': len({row['identity'] for row in validation}),
        'validation_row_count': len(validation), 'test_manifest_created': False,
        'train_config': str(train_config_path.resolve()),
        'evaluation_config': str(eval_config_path.resolve()),
        'pilot_split_root': str(split_out.resolve()),
        'labels': labels, 'train_identity_ids': selected_ids,
        'seed': seed, 'epochs': epochs, 'batch_size': batch_size,
        'learning_rate': learning_rate, 'device': 'cpu', 'cpu_threads': 2,
        'optimizer': 'AdamW', 'train_from': 'layer4',
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Create a small identity-disjoint real-data CPU pilot subset/config')
    parser.add_argument('--run-id', default=None)
    parser.add_argument('--identities', type=int, default=5)
    parser.add_argument('--images-per-identity', type=int, default=2)
    parser.add_argument('--batch-size', type=int, default=2)
    parser.add_argument('--epochs', type=int, default=1)
    parser.add_argument('--learning-rate', type=float, default=1e-5)
    parser.add_argument('--seed', type=int, default=20261124)
    args = parser.parse_args()
    run_id = args.run_id or f'cpu_pilot_{datetime.now().strftime("%Y%m%d_%H%M%S")}'
    result = prepare(run_id, args.identities, args.images_per_identity, args.batch_size,
                     args.epochs, args.learning_rate, args.seed)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
