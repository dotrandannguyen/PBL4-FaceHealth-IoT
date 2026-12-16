from __future__ import annotations
import argparse, json, sys, time
import torch
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import load_yaml
from src.evaluation.runner import evaluate_comparison, write_comparison
from src.evaluation.charts import plot_comparison
from src.evaluation.test_lock import verify_test_lock
from src.utils.io import sha256_file

def _rooted(value):
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()

def main():
    parser = argparse.ArgumentParser(description="Compare original and fine-tuned Buffalo embeddings")
    parser.add_argument("--config", type=Path, default=ROOT/"configs/evaluation.yaml")
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--run-id", default=None,
                        help="Optional unique output suffix; default uses current timestamp")
    args = parser.parse_args()
    config = load_yaml(args.config)
    torch.set_num_threads(max(1, int(config.get("cpu_threads", 2))))
    split_root = _rooted(config["split_root"])
    dataset_root = _rooted(config.get("dataset_root", "dataset/processed"))
    train_config = _rooted(config.get("train_config", "configs/train.yaml"))
    checkpoint = _rooted(config["finetuned_checkpoint"])
    original_onnx = _rooted(config["original_onnx"])
    finetuned_onnx = _rooted(config["finetuned_onnx"])
    validation_manifest = split_root/"validation.jsonl"
    target_manifest = split_root/f"{args.split}.jsonl"
    frozen_files = {
        "train_manifest": split_root/"train.jsonl",
        "validation_manifest": validation_manifest,
        "test_manifest": split_root/"test.jsonl",
        "labels": split_root/"labels.json",
        "split_summary": split_root/"split_summary.json",
    }
    if config.get("validation_comparison"):
        frozen_files["validation_comparison"] = _rooted(config["validation_comparison"])
    if config.get("selection_decision"):
        frozen_files["selection_decision"] = _rooted(config["selection_decision"])
    if args.split == "test":
        verify_test_lock(
            _rooted(config.get("test_lock", "results/metrics/test_selection.lock.json")),
            train_config, args.config, checkpoint, original_onnx, finetuned_onnx,
            frozen_files=frozen_files)
    result = evaluate_comparison(
        original_onnx, checkpoint, validation_manifest, target_manifest, dataset_root,
        target_far=float(config["target_far"]), target_name=args.split,
        device=config.get("device", "cpu"), batch_size=int(config.get("batch_size", 16)),
        finetuned_onnx=finetuned_onnx)
    result["evaluation_config_sha256"] = sha256_file(args.config)
    result["selection_and_threshold_source"] = "validation"
    result["test_used_for_selection"] = False
    run_id = args.run_id or time.strftime("%Y%m%d_%H%M%S")
    results_dir = _rooted(config["results_dir"])
    chart_root = _rooted(config.get("chart_dir", "results/charts"))/run_id
    output_json = results_dir/f"{args.split}_{run_id}_comparison.json"
    output_csv = results_dir/f"{args.split}_{run_id}_comparison.csv"
    if output_json.exists() or output_csv.exists() or chart_root.exists():
        raise FileExistsError("Evaluation output path already exists; choose another --run-id")
    write_comparison(result, output_json, output_csv)
    chart_paths = plot_comparison(result, chart_root)
    print(json.dumps({"state": result["state"], "split": args.split,
                      "files": [str(output_json), str(output_csv), *chart_paths]}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
