from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import torch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import load_yaml
from src.evaluation.test_lock import freeze_selection
from src.utils.io import sha256_file

def _rooted(value):
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT/path).resolve()

def main():
    parser = argparse.ArgumentParser(description="Freeze model selection and evaluation inputs before test")
    parser.add_argument("--train-config", type=Path, default=None)
    parser.add_argument("--evaluation-config", type=Path, default=ROOT/"configs/evaluation.yaml")
    parser.add_argument("--checkpoint", type=Path, default=None)
    parser.add_argument("--lock", type=Path, default=None)
    parser.add_argument("--export-report", type=Path, default=None)
    parser.add_argument("--validation-comparison", type=Path, default=None)
    parser.add_argument("--selection-decision", type=Path, default=None)
    args = parser.parse_args()
    eval_path = args.evaluation_config.resolve()
    eval_cfg = load_yaml(eval_path)
    train_path = args.train_config.resolve() if args.train_config else _rooted(eval_cfg.get("train_config", "configs/train.yaml"))
    train_cfg = load_yaml(train_path)
    checkpoint_path = args.checkpoint.resolve() if args.checkpoint else _rooted(
        str(train_cfg.get("checkpoint_dir", "checkpoints"))+"/best.pt")
    lock_path = args.lock.resolve() if args.lock else _rooted(
        eval_cfg.get("test_lock", "results/metrics/test_selection.lock.json"))
    export_report_path = args.export_report.resolve() if args.export_report else _rooted(
        eval_cfg.get("export_report", "reports/onnx_export_verification.json"))
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    if checkpoint.get("state") != "FINE_TUNING_CHECKPOINT" or not checkpoint.get("validation_metrics"):
        raise SystemExit("Cannot freeze test: checkpoint lacks validation-based selection")
    if not export_report_path.is_file():
        raise SystemExit(f"Cannot freeze test until ONNX export is verified: {export_report_path}")
    report = json.loads(export_report_path.read_text(encoding="utf-8"))
    if report.get("state") != "ONNX_EXPORT_VERIFIED":
        raise SystemExit("Cannot freeze test: ONNX parity report is not verified")
    if report.get("checkpoint_sha256") != sha256_file(checkpoint_path):
        raise SystemExit("Cannot freeze test: ONNX was exported from a different checkpoint")
    split_root = _rooted(eval_cfg["split_root"])
    frozen_files = {
        "train_manifest": split_root/"train.jsonl",
        "validation_manifest": split_root/"validation.jsonl",
        "test_manifest": split_root/"test.jsonl",
        "labels": split_root/"labels.json",
        "split_summary": split_root/"split_summary.json",
    }
    if args.validation_comparison:
        comparison_path = args.validation_comparison.resolve()
        comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
        if comparison.get("state") != "EVALUATED" or comparison.get("target_split") != "validation":
            raise SystemExit("Cannot freeze test: a completed validation comparison is required")
        if comparison.get("threshold_calibrated_on") != "validation only" or comparison.get("test_used_for_selection") is not False:
            raise SystemExit("Cannot freeze test: validation threshold provenance is invalid")
        frozen_files["validation_comparison"] = comparison_path
    if args.selection_decision:
        selection_path = args.selection_decision.resolve()
        selection = json.loads(selection_path.read_text(encoding="utf-8"))
        if selection.get("state") != "MODEL_SELECTION_FROZEN" or selection.get("selected_model") not in {"buffalo_original", "buffalo_finetuned"}:
            raise SystemExit("Cannot freeze test: validation model selection record is invalid")
        if selection.get("test_used_for_selection") is not False:
            raise SystemExit("Cannot freeze test: selection record says test was used")
        if args.validation_comparison and selection.get("validation_comparison_sha256") != sha256_file(args.validation_comparison):
            raise SystemExit("Cannot freeze test: selection record does not match validation comparison")
        frozen_files["selection_decision"] = selection_path
    result = freeze_selection(
        lock_path, train_path, eval_path, checkpoint_path,
        _rooted(eval_cfg["original_onnx"]), checkpoint["validation_metrics"],
        _rooted(eval_cfg["finetuned_onnx"]), frozen_files=frozen_files)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
