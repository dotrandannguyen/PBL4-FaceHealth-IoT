from pathlib import Path
import pytest
from src.evaluation.test_lock import freeze_selection, verify_test_lock

def test_selection_lock_binds_to_split_manifests(tmp_path):
    artifacts = {}
    for name in ("train.yaml", "eval.yaml", "checkpoint.pt", "original.onnx", "finetuned.onnx",
                 "train.jsonl", "validation.jsonl", "test.jsonl", "labels.json", "summary.json"):
        path = tmp_path/name
        path.write_text(name, encoding="utf-8")
        artifacts[name] = path
    lock = tmp_path/"selection.lock.json"
    frozen = {name: artifacts[name] for name in
              ("train.jsonl", "validation.jsonl", "test.jsonl", "labels.json", "summary.json")}
    record = freeze_selection(lock, artifacts["train.yaml"], artifacts["eval.yaml"],
        artifacts["checkpoint.pt"], artifacts["original.onnx"], {"macro_f1": 0.5},
        artifacts["finetuned.onnx"], frozen_files=frozen)
    assert record["state"] == "FROZEN_FOR_FINAL_TEST"
    verify_test_lock(lock, artifacts["train.yaml"], artifacts["eval.yaml"],
        artifacts["checkpoint.pt"], artifacts["original.onnx"], artifacts["finetuned.onnx"],
        frozen_files=frozen)
    artifacts["test.jsonl"].write_text("changed probe list", encoding="utf-8")
    with pytest.raises(PermissionError, match="test.jsonl"):
        verify_test_lock(lock, artifacts["train.yaml"], artifacts["eval.yaml"],
            artifacts["checkpoint.pt"], artifacts["original.onnx"], artifacts["finetuned.onnx"],
            frozen_files=frozen)
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        freeze_selection(lock, artifacts["train.yaml"], artifacts["eval.yaml"],
            artifacts["checkpoint.pt"], artifacts["original.onnx"], {"macro_f1": 0.5},
            artifacts["finetuned.onnx"], frozen_files=frozen)
