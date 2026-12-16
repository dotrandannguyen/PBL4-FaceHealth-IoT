from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.evaluation.metrics import calibrate_from_open_set, evaluate_open_set
from src.evaluation.runner import embed_rows_onnx
from src.utils.io import read_jsonl, sha256_file, write_csv, write_json_atomic


def run(output_dir: Path, run_id: str, target_far: float = 0.01, split_root: Path | None = None, dataset_root: Path | None = None) -> dict:
    output_dir = output_dir.resolve()
    json_path = output_dir / f'{run_id}.json'
    csv_path = output_dir / f'{run_id}.csv'
    if json_path.exists() or csv_path.exists():
        raise FileExistsError(f'Baseline output exists; preserving it: {json_path} / {csv_path}')

    original = ROOT / 'models/original/buffalo_l/w600k_r50.onnx'
    processed_root = Path(dataset_root).resolve() if dataset_root else ROOT / 'dataset/digiface/processed_320'
    split_root = Path(split_root).resolve() if split_root else ROOT / 'dataset/digiface/splits'
    validation_path = split_root / 'validation.jsonl'
    train_path = split_root / 'train.jsonl'
    summary_path = split_root / 'split_summary.json'
    for path in (original, validation_path, train_path, summary_path):
        if not path.is_file():
            raise FileNotFoundError(f'Required baseline input is missing: {path}')

    summary = json.loads(summary_path.read_text(encoding='utf-8'))
    if summary.get('identity_overlap') is not False or summary.get('image_path_overlap') is not False:
        raise ValueError('Split summary does not certify identity/image-path separation')
    rows = read_jsonl(validation_path)
    train_rows = read_jsonl(train_path)
    if not rows:
        raise ValueError('Validation manifest is empty')
    gallery = [row for row in rows if row.get('role') == 'gallery']
    known = [row for row in rows if row.get('role') == 'probe']
    unknown = [row for row in rows if row.get('role') == 'unknown_probe']
    if not gallery or not known or not unknown:
        raise ValueError('Validation must contain galleries, known probes, and unknown probes')
    train_ids = {str(row['identity']) for row in train_rows}
    validation_ids = {str(row['identity']) for row in rows}
    if train_ids & validation_ids:
        raise ValueError('Identity leakage between backbone training and baseline validation')
    gallery_paths = {str(row['path']) for row in gallery}
    if gallery_paths & {str(row['path']) for row in known + unknown}:
        raise ValueError('A gallery image is also listed as a probe')
    unknown_ids = {str(row['identity']) for row in unknown}
    if unknown_ids & {str(row['identity']) for row in gallery}:
        raise ValueError('An unknown identity appears in the validation gallery')

    wall_start = time.perf_counter()
    embeddings, timing = embed_rows_onnx(original, rows, processed_root, batch_size=1)
    embedding_wall_seconds = time.perf_counter() - wall_start
    calibration = calibrate_from_open_set(rows, embeddings, target_far)
    matching_start = time.perf_counter()
    metrics = evaluate_open_set(rows, embeddings, calibration['threshold'])
    matching_seconds = time.perf_counter() - matching_start

    details = metrics['predictions']
    known_details = [row for row in details if row['truth'] != 'UNKNOWN']
    unknown_details = [row for row in details if row['truth'] == 'UNKNOWN']
    known_count = len(known_details)
    unknown_count = len(unknown_details)
    top1_correct = sum(row['best_identity'] == row['truth']
                       for row in known_details if row['best_identity'] is not None)
    unknown_rejected = sum(row['prediction'] == 'UNKNOWN' for row in unknown_details)
    open_set_correct = sum(row['prediction'] == row['truth'] for row in details)

    failures = timing.get('failures', [])
    failure_by_path = {str(row['path']): str(row['reason']) for row in failures}
    csv_rows = []
    for row in details:
        csv_rows.append({
            'path': row['path'], 'truth': row['truth'], 'prediction': row['prediction'],
            'best_identity': row['best_identity'], 'best_similarity': row['best_similarity'],
            'threshold': calibration['threshold'],
            'embedding_failure': failure_by_path.get(str(row['path'])),
        })
    output_dir.mkdir(parents=True, exist_ok=True)
    if json_path.exists() or csv_path.exists():
        raise FileExistsError('Baseline output appeared while the run was executing')
    write_csv(csv_path, csv_rows)
    result = {
        'state': 'BASELINE_VALIDATION_COMPLETED',
        'experiment': 'Buffalo L original ONNX baseline on DigiFace synthetic validation only',
        'target_split': 'validation',
        'test_used': False,
        'model': {
            'path': str(original.resolve()), 'sha256': sha256_file(original),
            'bytes': original.stat().st_size, 'runtime': 'ONNX Runtime CPU',
            'embedding_dimension': 512, 'output_l2_normalized': True,
        },
        'dataset': {
            'name': 'Microsoft DigiFace-1M P1 synthetic subset',
            'validation_manifest': str(validation_path.resolve()),
            'validation_manifest_sha256': sha256_file(validation_path),
            'aligned_root': str(processed_root.resolve()),
            'gallery_rows': len(gallery), 'known_probe_rows': len(known),
            'unknown_probe_rows': len(unknown), 'total_rows': len(rows),
            'train_validation_identity_overlap': False,
            'gallery_probe_path_overlap': False,
            'validation_limitations': [
                'Synthetic-to-synthetic exploratory result; not employee/webcam evidence.',
                'Validation has only 15 unknown probes; the threshold estimate is high-variance.',
                'DigiFace has no capture-session metadata; session independence is not claimed.',
            ],
        },
        'threshold_calibration': {**calibration, 'target_far': float(target_far),
                                  'calibration_source': 'validation only'},
        'metrics': {
            **metrics,
            'known_top1_accuracy': top1_correct / known_count if known_count else None,
            'known_top1_numerator': top1_correct, 'known_top1_denominator': known_count,
            'unknown_rejection_rate': unknown_rejected / unknown_count if unknown_count else None,
            'unknown_rejection_numerator': unknown_rejected,
            'unknown_rejection_denominator': unknown_count,
            'open_set_identification_accuracy': open_set_correct / len(details) if details else None,
            'open_set_correct_numerator': open_set_correct,
            'open_set_correct_denominator': len(details),
            'metric_definitions': {
                'known_top1_accuracy': 'Known probes whose max-cosine gallery identity is correct before thresholding / all known probes; missing embeddings count incorrect.',
                'known_identification_accuracy': 'Known probes accepted as their true identity / all known probes; denominator includes embedding failures.',
                'unknown_false_accept_rate': 'Unknown probes accepted as any registered identity / all unknown probes; denominator includes embedding failures.',
                'unknown_rejection_rate': 'Unknown probes classified UNKNOWN / all unknown probes; NO_DECISION is not counted as rejection.',
                'known_false_reject_rate': 'Known probes rejected as UNKNOWN / all known probes; NO_DECISION is reported separately.',
                'known_identity_misidentification_rate': 'Known probes accepted as a wrong registered identity / all known probes.',
                'no_decision_rate': 'Probe rows without usable embeddings / all probe rows.',
                'open_set_identification_accuracy': 'Correct known identity decisions plus correctly rejected unknown decisions / all probe rows; NO_DECISION is incorrect.',
            },
        },
        'processing': {
            **timing,
            'embedding_wall_seconds_including_image_decode_and_blob_preparation': embedding_wall_seconds,
            'matching_seconds_including_metric_aggregation': matching_seconds,
            'total_probe_count': len(details),
            'model_only_embedding_time_scope': 'runner per-image inference timing excludes image decode/blob preparation; wall time above includes them.',
        },
        'output_files': {'json': str(json_path.resolve()), 'per_probe_csv': str(csv_path.resolve())},
        'warnings': [
            'This is a small synthetic validation baseline, not a human/production benchmark.',
            'Threshold uncertainty is high because the validation set contains only 15 unknown probes.',
        ],
    }
    write_json_atomic(json_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description='Run Buffalo original ONNX baseline on DigiFace validation only')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'results/metrics')
    parser.add_argument('--run-id', default='buffalo_baseline_validation')
    parser.add_argument('--target-far', type=float, default=0.01)
    parser.add_argument('--split-root', type=Path, default=ROOT / 'dataset/digiface/splits')
    parser.add_argument('--dataset-root', type=Path, default=ROOT / 'dataset/digiface/processed_320')
    args = parser.parse_args()
    result = run(args.output_dir, args.run_id, args.target_far, args.split_root, args.dataset_root)

    print(json.dumps({
        'state': result['state'], 'outputs': result['output_files'],
        'threshold': result['threshold_calibration'], 'metrics': result['metrics'],
        'processing': result['processing'],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
