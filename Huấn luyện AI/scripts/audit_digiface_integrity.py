from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path, PurePosixPath

from PIL import Image, UnidentifiedImageError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.utils.io import read_jsonl, sha256_file, write_json_atomic


def _inside(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if root.resolve() not in candidate.parents:
        raise ValueError(f'Path escapes root: {relative!r}')
    return candidate


def _record_error(errors: list[dict], stage: str, path: str, reason: str) -> None:
    errors.append({'stage': stage, 'path': path, 'reason': reason})


def audit(output: Path) -> dict:
    errors: list[dict] = []
    ruda_path = ROOT / 'reports/digiface_ruda_acceptance.json'
    preparation_path = ROOT / 'dataset/digiface/selected/preparation_report.json'
    raw_manifest_path = ROOT / 'dataset/digiface/selected/raw_manifest.jsonl'
    raw_root = ROOT / 'dataset/digiface/selected/raw'
    processed_root = ROOT / 'dataset/digiface/processed_320'
    processed_manifest_path = processed_root / 'manifest.jsonl'
    split_root = ROOT / 'dataset/digiface/splits'
    required = [ruda_path, preparation_path, raw_manifest_path, raw_root,
                processed_manifest_path, split_root / 'train.jsonl',
                split_root / 'validation.jsonl', split_root / 'test.jsonl',
                split_root / 'labels.json', split_root / 'split_summary.json']
    for path in required:
        if not path.exists():
            _record_error(errors, 'presence', str(path), 'required_input_missing')
    if errors:
        return {'state': 'FAIL', 'errors': errors, 'checked_inputs': [str(p) for p in required]}

    ruda = json.loads(ruda_path.read_text(encoding='utf-8'))
    consent_text = str(ruda.get('confirmation_text') or '').lower()
    if not ruda.get('agreement_name') or 'microsoft' not in str(ruda.get('terms_source_url', '')).lower():
        _record_error(errors, 'ruda', str(ruda_path), 'agreement_name_or_official_terms_source_missing')
    if 'non-commercial' not in consent_text and 'phi thương mại' not in consent_text:
        _record_error(errors, 'ruda', str(ruda_path), 'group_noncommercial_attestation_not_found')
    if 'user-provided' not in str(ruda.get('record_type', '')).lower():
        _record_error(errors, 'ruda', str(ruda_path), 'attestation_provenance_not_marked_as_user_provided')

    preparation = json.loads(preparation_path.read_text(encoding='utf-8'))
    if preparation.get('state') != 'PREPARED':
        _record_error(errors, 'preparation', str(preparation_path), 'preparation_state_not_PREPARED')
    if preparation.get('license', {}).get('confirmation_flag_was_set') is not True:
        _record_error(errors, 'preparation', str(preparation_path), 'R-UDA_confirmation_flag_missing')
    if preparation.get('source', {}).get('whole_archive_saved_locally') is not False:
        _record_error(errors, 'preparation', str(preparation_path), 'whole_archive_saved_or_not_recorded_as_absent')

    raw_rows = read_jsonl(raw_manifest_path)
    raw_by_path: dict[str, dict] = {}
    raw_ids = collections.Counter()
    raw_hashes = collections.defaultdict(list)
    raw_actual = {p.relative_to(raw_root).as_posix() for p in raw_root.rglob('*') if p.is_file()}
    for row in raw_rows:
        rel = str(row.get('path') or '')
        identity = str(row.get('identity') or '')
        if not rel or not identity or rel in raw_by_path:
            _record_error(errors, 'raw_manifest', rel, 'empty_or_duplicate_path_or_identity')
            continue
        try:
            pure = PurePosixPath(rel)
            if pure.is_absolute() or '..' in pure.parts or '\\' in rel:
                raise ValueError('unsafe_relative_path')
            path = _inside(raw_root, rel)
        except ValueError as exc:
            _record_error(errors, 'raw_path', rel, str(exc))
            continue
        raw_by_path[rel] = row
        raw_ids[identity] += 1
        if row.get('status') != 'readable':
            _record_error(errors, 'raw_manifest', rel, 'manifest_status_not_readable')
            continue
        expected_hash = row.get('sha256')
        if not path.is_file():
            _record_error(errors, 'raw_image', rel, 'file_missing')
            continue
        if not expected_hash or sha256_file(path) != expected_hash:
            _record_error(errors, 'raw_hash', rel, 'missing_or_mismatched_sha256')
            continue
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                image.load()
                if image.size != (112, 112):
                    _record_error(errors, 'raw_dimensions', rel, f'unexpected_size_{image.size}')
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            _record_error(errors, 'raw_decode', rel, f'{type(exc).__name__}:{exc}')
        raw_hashes[expected_hash].append(rel)
    if raw_actual != set(raw_by_path):
        _record_error(errors, 'raw_inventory', str(raw_root),
                      f'actual_files={len(raw_actual)} manifest_files={len(raw_by_path)}')

    processed_rows = read_jsonl(processed_manifest_path)
    processed_by_source: dict[str, dict] = {}
    processed_actual = {p.relative_to(processed_root).as_posix() for p in processed_root.rglob('*.jpg') if p.is_file()}
    processed_hashes = collections.defaultdict(list)
    for row in processed_rows:
        source_rel = str(row.get('source_rel') or '')
        output_rel = str(row.get('processed_rel') or '')
        identity = str(row.get('identity') or '')
        if not source_rel or not output_rel or source_rel in processed_by_source:
            _record_error(errors, 'processed_manifest', source_rel, 'empty_or_duplicate_source_path')
            continue
        raw = raw_by_path.get(source_rel)
        if raw is None or raw.get('status') != 'readable' or str(raw.get('identity')) != identity:
            _record_error(errors, 'provenance', source_rel, 'processed_identity_or_source_provenance_mismatch')
            continue
        try:
            pure = PurePosixPath(output_rel)
            if pure.is_absolute() or '..' in pure.parts or '\\' in output_rel:
                raise ValueError('unsafe_relative_path')
            crop = _inside(processed_root, output_rel)
        except ValueError as exc:
            _record_error(errors, 'processed_path', output_rel, str(exc))
            continue
        if not crop.is_file():
            _record_error(errors, 'processed_image', output_rel, 'file_missing')
            continue
        try:
            with Image.open(crop) as image:
                image.verify()
            with Image.open(crop) as image:
                image.load()
                if image.size != (112, 112):
                    _record_error(errors, 'processed_dimensions', output_rel, f'unexpected_size_{image.size}')
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            _record_error(errors, 'processed_decode', output_rel, f'{type(exc).__name__}:{exc}')
            continue
        digest = sha256_file(crop)
        processed_hashes[digest].append(output_rel)
        processed_by_source[source_rel] = {**row, 'computed_processed_sha256': digest}
    if processed_actual != {str(row.get('processed_rel')) for row in processed_rows}:
        _record_error(errors, 'processed_inventory', str(processed_root),
                      f'actual_jpg_files={len(processed_actual)} manifest_files={len(processed_rows)}')

    split_summary = json.loads((split_root / 'split_summary.json').read_text(encoding='utf-8'))
    labels = json.loads((split_root / 'labels.json').read_text(encoding='utf-8'))
    split_rows = {name: read_jsonl(split_root / f'{name}.jsonl') for name in ('train', 'validation', 'test')}
    identities = {name: {str(row.get('identity')) for row in rows} for name, rows in split_rows.items()}
    paths = {name: {str(row.get('path')) for row in rows} for name, rows in split_rows.items()}
    hashes = {name: {str(row.get('sha256')) for row in rows} for name, rows in split_rows.items()}
    for a, b in (('train', 'validation'), ('train', 'test'), ('validation', 'test')):
        if identities[a] & identities[b]:
            _record_error(errors, 'split_identity_leakage', f'{a}/{b}', 'identity_overlap')
        if paths[a] & paths[b]:
            _record_error(errors, 'split_path_leakage', f'{a}/{b}', 'path_overlap')
        if hashes[a] & hashes[b]:
            _record_error(errors, 'split_hash_leakage', f'{a}/{b}', 'source_hash_overlap')
    if set(labels) != identities['train']:
        _record_error(errors, 'labels', str(split_root / 'labels.json'), 'class_mapping_does_not_match_train_identities')
    if sorted(labels.values()) != list(range(len(labels))):
        _record_error(errors, 'labels', str(split_root / 'labels.json'), 'class_indices_not_contiguous')
    for row in split_rows['train']:
        if labels.get(str(row.get('identity'))) != row.get('label'):
            _record_error(errors, 'labels', str(row.get('path')), 'train_label_index_mismatch')
    for split_name in ('validation', 'test'):
        rows = split_rows[split_name]
        gallery_paths = {str(r.get('path')) for r in rows if r.get('role') == 'gallery'}
        probe_paths = {str(r.get('path')) for r in rows if r.get('role') in {'probe', 'unknown_probe'}}
        gallery_ids = {str(r.get('identity')) for r in rows if r.get('role') == 'gallery'}
        unknown_ids = {str(r.get('identity')) for r in rows if r.get('role') == 'unknown_probe'}
        if gallery_paths & probe_paths:
            _record_error(errors, 'gallery_probe_leakage', split_name, 'same_path_in_gallery_and_probe')
        if gallery_ids & unknown_ids:
            _record_error(errors, 'unknown_gallery_leakage', split_name, 'unknown_identity_in_gallery')
        for row in rows:
            source = str(row.get('source_rel') or '')
            processed = processed_by_source.get(source)
            if processed is None or processed.get('identity') != row.get('identity'):
                _record_error(errors, 'split_provenance', str(row.get('path')), 'split_row_missing_processed_provenance')
            elif row.get('processed_sha256') != processed.get('computed_processed_sha256'):
                _record_error(errors, 'split_processed_hash', str(row.get('path')), 'processed_sha256_mismatch')

    result = {
        'state': 'PASS' if not errors else 'FAIL',
        'ruda_attestation_present': True,
        'raw_identity_count': len(raw_ids),
        'raw_image_count': len(raw_rows),
        'raw_actual_file_count': len(raw_actual),
        'raw_readable_manifest_count': sum(row.get('status') == 'readable' for row in raw_rows),
        'raw_exact_duplicate_groups': [paths for paths in raw_hashes.values() if len(paths) > 1],
        'processed_manifest_count': len(processed_rows),
        'processed_actual_jpg_count': len(processed_actual),
        'processed_identity_count': len({str(row.get('identity')) for row in processed_rows}),
        'processed_exact_duplicate_groups': [paths for paths in processed_hashes.values() if len(paths) > 1],
        'split_summary': split_summary,
        'split_row_counts': {name: len(rows) for name, rows in split_rows.items()},
        'split_identity_counts': {name: len(value) for name, value in identities.items()},
        'split_identity_path_hash_disjoint': not errors,
        'raw_manifest_sha256': sha256_file(raw_manifest_path),
        'processed_manifest_sha256': sha256_file(processed_manifest_path),
        'errors': errors,
    }
    output = output.resolve()
    if ROOT.resolve() not in output.parents:
        raise ValueError(f'Audit output must stay inside project root: {output}')
    if output.exists():
        raise FileExistsError(f'Preserving existing audit output: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(output, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description='Verify DigiFace raw/crop manifests, hashes, labels, and split integrity')
    parser.add_argument('--output', type=Path, default=ROOT / 'results/metrics/digiface_integrity_audit.json')
    args = parser.parse_args()
    result = audit(args.output)
    print(json.dumps({k: v for k, v in result.items() if k not in {'split_summary', 'errors', 'raw_exact_duplicate_groups', 'processed_exact_duplicate_groups'}}, indent=2, ensure_ascii=False))
    if result['errors']:
        print(json.dumps({'errors': result['errors'][:100], 'error_count': len(result['errors'])}, indent=2, ensure_ascii=False))
    return 0 if result['state'] == 'PASS' else 2


if __name__ == '__main__':
    raise SystemExit(main())
