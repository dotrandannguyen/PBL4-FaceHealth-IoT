from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from src.utils.io import sha256_file, write_json_atomic

def _collect_paths(train_config, evaluation_config, checkpoint, original_onnx,
                   finetuned_onnx=None, frozen_files=None):
    paths = {"train_config": Path(train_config), "evaluation_config": Path(evaluation_config),
             "checkpoint": Path(checkpoint), "original_onnx": Path(original_onnx)}
    if finetuned_onnx is not None:
        paths["finetuned_onnx"] = Path(finetuned_onnx)
    if frozen_files:
        paths.update({str(name): Path(path) for name, path in frozen_files.items()})
    return paths

def freeze_selection(lock_path, train_config, evaluation_config, checkpoint, original_onnx,
                     validation_summary, finetuned_onnx=None, frozen_files=None):
    lock = Path(lock_path)
    if lock.exists():
        raise FileExistsError(f"Selection lock exists; refusing to overwrite: {lock}")
    paths = _collect_paths(train_config, evaluation_config, checkpoint, original_onnx,
                           finetuned_onnx, frozen_files)
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Cannot freeze final model selection; missing files: {missing}")
    record = {
        "state": "FROZEN_FOR_FINAL_TEST",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": {name: sha256_file(path) for name, path in paths.items()},
        "paths": {name: str(path.resolve()) for name, path in paths.items()},
        "validation_summary": validation_summary,
        "instruction": "Do not change configs, manifests, aligned evaluation images, or selected checkpoint after opening the test set.",
    }
    write_json_atomic(lock, record)
    return record

def verify_test_lock(lock_path, train_config, evaluation_config, checkpoint, original_onnx,
                     finetuned_onnx=None, frozen_files=None):
    import json
    lock = Path(lock_path)
    if not lock.is_file():
        raise PermissionError("Independent test is locked until model selection and input hashes are frozen")
    record = json.loads(lock.read_text(encoding="utf-8"))
    if record.get("state") != "FROZEN_FOR_FINAL_TEST":
        raise PermissionError("Test lock has no valid frozen model-selection state")
    paths = _collect_paths(train_config, evaluation_config, checkpoint, original_onnx,
                           finetuned_onnx, frozen_files)
    for name, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"Frozen file is missing: {path}")
        if record.get("sha256", {}).get(name) != sha256_file(path):
            raise PermissionError(f"Test remains locked because frozen input {name} changed")
    return record
