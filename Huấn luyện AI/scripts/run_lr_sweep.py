from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path, PurePosixPath

import torch
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TRIALS = {
    "A_layer4_lr1e-5": ("A_layer4_lr1e-5.yaml", "layer4", 1e-5),
    "B_layer4_lr3e-6": ("B_layer4_lr3e-6.yaml", "layer4", 3e-6),
    "C_layer3_lr1e-6": ("C_layer3_lr1e-6.yaml", "layer3", 1e-6),
}
MAX_EPOCHS, PATIENCE, EFFECTIVE_BATCH = 10, 3, 16
# Keep the randomly initialized ArcFace classification head's optimizer rate
# fixed across candidates so the sweep isolates backbone LR and unfreezing depth.
ARCFACE_HEAD_LR = 1e-4


def _sha(path: Path) -> str:
    from src.utils.io import sha256_file
    return sha256_file(path)


def audit_train_validation() -> dict:
    """Audit only Train and Validation; never open the previously viewed Test split."""
    from src.utils.io import read_jsonl
    split = ROOT / "dataset/digiface/splits"
    image_root = (ROOT / "dataset/digiface/processed_320").resolve()
    acceptance = json.loads((ROOT / "reports/digiface_ruda_acceptance.json").read_text(encoding="utf-8"))
    confirmation = str(acceptance.get("confirmation_text", "")).lower()
    if "user-provided" not in str(acceptance.get("record_type", "")).lower():
        raise ValueError("Missing user-provided DigiFace R-UDA acceptance record")
    if "github.com/microsoft/digiface1m" not in str(acceptance.get("terms_source_url", "")).lower():
        raise ValueError("The recorded terms source is not Microsoft's DigiFace-1M license")
    if not any(word in confirmation for word in ("academic", "học thuật")) or not any(
        word in confirmation for word in ("non-commercial", "phi thương mại")
    ):
        raise ValueError("R-UDA record does not state academic non-commercial scope")
    split_summary = json.loads((split / "split_summary.json").read_text(encoding="utf-8"))
    if split_summary.get("state") not in {"READY", "READY_WITH_WARNINGS"}:
        raise ValueError(f"Dataset split is not ready: {split_summary.get('state')}")
    if any(split_summary.get(key) is not False for key in
           ("identity_overlap", "image_path_overlap", "exact_hash_overlap")):
        raise ValueError("The recorded split audit does not certify identity/path/hash isolation")
    train = read_jsonl(split / "train.jsonl")
    validation = read_jsonl(split / "validation.jsonl")
    labels = json.loads((split / "labels.json").read_text(encoding="utf-8"))
    train_ids = {str(row["identity"]) for row in train}
    val_ids = {str(row["identity"]) for row in validation}
    if (len(train), len(train_ids), len(validation), len(val_ids)) != (4309, 60, 60, 20):
        raise ValueError("Train/Validation counts differ from the verified 4,309/60-ID and 60/20-ID split")
    if train_ids & val_ids or set(labels) != train_ids or sorted(map(int, labels.values())) != list(range(60)):
        raise ValueError("Train labels are invalid or identity leakage was detected")
    gallery = {str(r["identity"]) for r in validation if r.get("role") == "gallery"}
    known = {str(r["identity"]) for r in validation if r.get("role") == "probe"}
    unknown = {str(r["identity"]) for r in validation if r.get("role") == "unknown_probe"}
    if not gallery or gallery != known or gallery & unknown or train_ids & (gallery | unknown):
        raise ValueError("Validation Gallery/Known/Unknown identity protocol is inconsistent")
    paths, hashes = set(), set()
    for rows, expected_split in ((train, "train"), (validation, "validation")):
        for row in rows:
            if row.get("split") != expected_split or not row.get("processed_sha256"):
                raise ValueError(f"Unexpected split label or missing image hash: {row.get('path')}")
            pure = PurePosixPath(str(row["path"]))
            if pure.is_absolute() or ".." in pure.parts or "\\" in str(row["path"]):
                raise ValueError(f"Unsafe image path in manifest: {row.get('path')}")
            path = image_root.joinpath(*pure.parts).resolve()
            if image_root not in path.parents or not path.is_file():
                raise FileNotFoundError(f"Missing/outside aligned image: {row.get('path')}")
            digest = str(row["processed_sha256"])
            if _sha(path) != digest:
                raise ValueError(f"Aligned image SHA-256 mismatch: {row['path']}")
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                if image.size != (112, 112):
                    raise ValueError(f"Expected 112x112 crop: {row['path']}")
                image.convert("RGB").load()
            key = (str(row["path"]), digest)
            if key[0] in paths or key[1] in hashes:
                raise ValueError(f"Duplicate path/content in Train or Validation: {key[0]}")
            paths.add(key[0]); hashes.add(key[1])
    source = ROOT / "models/original/buffalo_l/w600k_r50.onnx"
    report = json.loads((ROOT / "reports/02_weight_compatibility.json").read_text(encoding="utf-8"))
    if report.get("state") != "VERIFIED" or report.get("weights_sha256") != _sha(source):
        raise ValueError("Buffalo ONNX does not match the verified compatibility report")
    return {
        "state": "DATA_AND_WEIGHT_PREFLIGHT_PASS", "train_images": len(train),
        "train_identities": len(train_ids), "validation_rows": len(validation),
        "validation_identities": len(val_ids), "gallery_identities": len(gallery),
        "unknown_identities": len(unknown), "checked_images": len(train) + len(validation),
        "aligned_size": [112, 112], "test_manifest_opened": False,
        "train_validation_identity_overlap": 0, "train_validation_path_hash_overlap": 0,
        "buffalo_weights_sha256": _sha(source), "weight_mapping_state": "VERIFIED",
        "selection_metric": "validation Macro-F1; each model has its own MAX-Cosine gallery and threshold",
    }


def choose_batch(free_bytes: int) -> tuple[int, int, float]:
    gib = free_bytes / (1024 ** 3)
    if gib < 6:
        raise RuntimeError(f"Only {gib:.2f} GiB free VRAM; sweep blocked below the 6 GiB floor")
    batch = 8 if gib >= 12 else 4 if gib >= 8 else 2
    return batch, math.ceil(EFFECTIVE_BATCH / batch), gib


def _write_same_or_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"Preserving different existing artifact: {path}")
        return
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def _write_csv_same_or_new(path: Path, rows: list[dict]) -> None:
    buffer = io.StringIO(newline="")
    fields = list(dict.fromkeys(key for row in rows for key in row))
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader(); writer.writerows(rows)
    _write_same_or_new(path, buffer.getvalue())


def _comparison_rows(comparison: dict) -> list[dict]:
    rows = []
    for name, item in comparison["models"].items():
        metric, timing = item["target_metrics"], item["embedding_timing"]
        rows.append({
            "model": name, "split": comparison["target_split"],
            "threshold": item["validation_threshold"]["threshold"],
            "known_identification_accuracy": metric["known_identification_accuracy"],
            "unknown_false_accept_rate": metric["unknown_false_accept_rate"],
            "known_false_reject_rate": metric["known_false_reject_rate"],
            "known_identity_misidentification_rate": metric["known_identity_misidentification_rate"],
            "no_decision_rate": metric["no_decision_rate"],
            "macro_precision": metric["classification_metrics"]["macro_precision"],
            "macro_recall": metric["classification_metrics"]["macro_recall"],
            "macro_f1": metric["classification_metrics"]["macro_f1"],
            "embedding_time_ms_mean": timing["embedding_time_per_image_ms_mean"],
            "matching_time_ms_per_probe": item["matching_time_per_probe_ms"],
            "inference_model_bytes": item["inference_model_bytes"],
            "checkpoint_bytes": item["checkpoint_bytes"],
        })
    return rows


def _assert_candidate_checkpoint(checkpoint: dict, name: str, stage: str, lr: float,
                                labels: dict, source_hash: str,
                                train_hash: str, validation_hash: str,
                                template: dict) -> None:
    if checkpoint.get("state") != "FINE_TUNING_CHECKPOINT":
        raise ValueError(f"{name} checkpoint has an invalid state")
    if checkpoint.get("source_onnx_sha256") != source_hash:
        raise ValueError(f"{name} checkpoint was not initialized from the current Buffalo weights")
    if checkpoint.get("training_data_manifest_sha256") != train_hash:
        raise ValueError(f"{name} checkpoint used a different Train manifest")
    if checkpoint.get("validation_data_manifest_sha256") != validation_hash:
        raise ValueError(f"{name} checkpoint used a different Validation manifest")
    if checkpoint.get("identity_to_index") != labels:
        raise ValueError(f"{name} checkpoint has a different ArcFace identity mapping")
    config = checkpoint.get("training_config", {})
    expected = {
        "seed": 20261122, "train_from": stage, "freeze_mode": "partial",
        "train_embedding_neck": False, "learning_rate": lr,
        "backbone_learning_rate": lr, "arcface_head_learning_rate": ARCFACE_HEAD_LR,
        "weight_decay": template["weight_decay"], "optimizer": template["optimizer"],
        "arcface_scale": template["arcface_scale"], "arcface_margin": template["arcface_margin"],
        "epochs": MAX_EPOCHS, "early_stopping_patience": PATIENCE,
        "augmentation": template.get("augmentation", {}),
    }
    for key, expected_value in expected.items():
        if config.get(key) != expected_value:
            raise ValueError(f"{name} checkpoint config mismatch for {key}")
    actual_effective = int(config.get("batch_size", 1)) * int(config.get("gradient_accumulation_steps", 1))
    if actual_effective != EFFECTIVE_BATCH:
        raise ValueError(f"{name} checkpoint changed the intended effective batch size")


def _train_one(name: str, template_name: str, stage: str, lr: float, run_id: str,
               output: Path, batch: int, accumulation: int) -> dict:
    from src.config import load_yaml
    from src.training.train import train
    from src.utils.io import read_jsonl
    split = ROOT / "dataset/digiface/splits"
    train_rows = read_jsonl(split / "train.jsonl")
    val_rows = read_jsonl(split / "validation.jsonl")
    labels = json.loads((split / "labels.json").read_text(encoding="utf-8"))
    train_hash = _sha(split / "train.jsonl")
    validation_hash = _sha(split / "validation.jsonl")
    source_hash = _sha(ROOT / "models/original/buffalo_l/w600k_r50.onnx")
    template = load_yaml(ROOT / "configs/lr_sweep" / template_name)
    trial_root = output / "candidates" / name
    attempts_root = trial_root / "attempts"
    attempts_root.mkdir(parents=True, exist_ok=True)
    for folder in sorted(attempts_root.glob("attempt_*"), reverse=True):
        summary_path = folder / "training_summary.json"
        if summary_path.is_file():
            record = json.loads(summary_path.read_text(encoding="utf-8"))
            if record.get("state") == "FINE_TUNING_COMPLETED" and record.get("candidate") == name:
                best_path = Path(record["training"]["checkpoint_best"])
                payload = torch.load(best_path, map_location="cpu", weights_only=False)
                _assert_candidate_checkpoint(payload, name, stage, lr, labels, source_hash,
                                             train_hash, validation_hash, template)
                print(f"REUSE {name} completed at epoch {record['training'].get('selected_epoch')}", flush=True)
                return record

    prior_latest = prior_best = None
    attempt_dirs = sorted(path for path in attempts_root.glob("attempt_*") if path.is_dir())
    for folder in reversed(attempt_dirs):
        latest, best = folder / "checkpoints/latest.pt", folder / "checkpoints/best.pt"
        if latest.is_file() and best.is_file():
            checkpoint = torch.load(latest, map_location="cpu", weights_only=False)
            _assert_candidate_checkpoint(checkpoint, name, stage, lr, labels, source_hash,
                                         train_hash, validation_hash, template)
            best_payload = torch.load(best, map_location="cpu", weights_only=False)
            _assert_candidate_checkpoint(best_payload, name, stage, lr, labels, source_hash,
                                         train_hash, validation_hash, template)
            prior_latest, prior_best = latest, best
            break

    completed = None
    if prior_latest:
        checkpoint = torch.load(prior_latest, map_location="cpu", weights_only=False)
        best = torch.load(prior_best, map_location="cpu", weights_only=False)
        _assert_candidate_checkpoint(best, name, stage, lr, labels, source_hash,
                                     train_hash, validation_hash, template)
        epoch = int(checkpoint.get("epoch", 0)); best_epoch = checkpoint.get("best_epoch")
        stopped = epoch >= MAX_EPOCHS or (best_epoch is not None and epoch - int(best_epoch) >= PATIENCE)
        if stopped:
            completed = {
                "state": "FINE_TUNING_COMPLETED", "run_id": checkpoint.get("run_id"),
                "experiment_run_id": checkpoint.get("experiment_run_id"), "seed": checkpoint.get("seed"),
                "device_used": "cuda", "identity_count": len(labels), "training_image_count": len(train_rows),
                "validation_row_count": len(val_rows), "optimizer_steps": checkpoint.get("optimizer_steps"),
                "selected_epoch": best.get("epoch"), "history": checkpoint.get("history", []),
                "training_elapsed_seconds": sum(float(x.get("epoch_elapsed_seconds", 0)) for x in checkpoint.get("history", [])),
                "selected_validation_metrics": best.get("validation_metrics"),
                "checkpoint_best": str(prior_best.resolve()), "checkpoint_latest": str(prior_latest.resolve()),
                "source_onnx_sha256": source_hash, "parameter_change_summary": checkpoint.get("parameter_change_summary"),
                "trainable_parameter_names": checkpoint.get("trainable_parameter_names", []),
                "backbone_learning_rate": lr, "arcface_head_learning_rate": ARCFACE_HEAD_LR,
                "training_was_run_on_real_data": True,
            }
            record = {"state": "FINE_TUNING_COMPLETED", "candidate": name,
                      "config": checkpoint.get("training_config"), "training": completed,
                      "recovered_from_checkpoint": True}
            _write_same_or_new(attempt_dirs[-1] / "training_summary.json",
                               json.dumps(record, indent=2, ensure_ascii=False) + "\n")
            return record

    attempt_num = max((int(path.name.rsplit("_", 1)[-1]) for path in attempt_dirs), default=0) + 1
    effective = int(batch) * int(accumulation)
    retries = 0
    while retries <= 2:
        attempt_dir = attempts_root / f"attempt_{attempt_num:02d}"
        attempt_dir.mkdir(parents=True, exist_ok=False)
        config = load_yaml(ROOT / "configs/lr_sweep" / template_name)
        config.update({
            "device": "cuda", "epochs": MAX_EPOCHS, "early_stopping_patience": PATIENCE,
            "train_from": stage, "freeze_mode": "partial", "train_embedding_neck": False,
            "learning_rate": lr, "backbone_learning_rate": lr,
            "arcface_head_learning_rate": ARCFACE_HEAD_LR,
            "batch_size": batch, "gradient_accumulation_steps": accumulation, "num_workers": 0,
            "mixed_precision": False,
            "dataset_root": str((ROOT / "dataset/digiface/processed_320").resolve()),
            "split_root": str((ROOT / "dataset/digiface/splits").resolve()),
            "original_weights": str((ROOT / "models/original/buffalo_l/w600k_r50.onnx").resolve()),
            "compatibility_report": str((ROOT / "reports/02_weight_compatibility.json").resolve()),
            "checkpoint_dir": str((attempt_dir / "checkpoints").resolve()),
            "log_dir": str((attempt_dir / "logs").resolve()),
            "metric_dir": str((attempt_dir / "metrics").resolve()),
            "chart_dir": str((attempt_dir / "charts").resolve()),
            "resume_from": str(prior_latest.resolve()) if prior_latest else None,
            "resume_best_from": str(prior_best.resolve()) if prior_best else None,
            "run_id": f"{run_id}_{name}_a{attempt_num:02d}",
            "experiment_run_id": f"{run_id}_{name}",
        })
        if batch * accumulation != effective:
            raise RuntimeError("OOM retry did not preserve effective batch size")
        cfg_path = attempt_dir / "train.yaml"
        cfg_text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
        _write_same_or_new(cfg_path, cfg_text)
        print(f"TRAIN {name}: {stage=}, backbone LR={lr:.1e}, ArcFace head LR={ARCFACE_HEAD_LR:.1e}, batch={batch}, accumulation={accumulation}, resume={bool(prior_latest)}", flush=True)
        try:
            training = train(cfg_path)
            record = {"state": "FINE_TUNING_COMPLETED", "candidate": name,
                      "config": config, "config_sha256": _sha(cfg_path),
                      "training": training, "recovered_from_checkpoint": False}
            _write_same_or_new(attempt_dir / "training_summary.json",
                               json.dumps(record, indent=2, ensure_ascii=False) + "\n")
            return record
        except RuntimeError as exc:
            if "out of memory" not in str(exc).lower() or retries >= 2:
                raise
            latest = Path(config["checkpoint_dir"]) / "latest.pt"
            best = Path(config["checkpoint_dir"]) / "best.pt"
            if latest.is_file() and best.is_file():
                prior_latest, prior_best = latest, best
            else:
                prior_latest = prior_best = None
            torch.cuda.empty_cache()
            batch = max(1, batch // 2)
            accumulation = math.ceil(effective / batch)
            retries += 1; attempt_num += 1
            (attempt_dir / "OOM_RETRY.txt").write_text(
                f"CUDA OOM; retry {retries}/2; batch={batch}; accumulation={accumulation}; effective={effective}\n",
                encoding="utf-8")
            print(f"Bounded OOM retry {retries}/2: batch={batch}, accumulation={accumulation}", flush=True)
    raise RuntimeError(f"CUDA OOM retry limit exhausted for {name}")


def run(run_id: str, output_root: Path, preflight_only: bool = False) -> dict:
    from src.utils.environment import environment_report
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", run_id):
        raise ValueError("run-id may contain only letters, digits, underscore or hyphen (max 48)")
    output_root = output_root.resolve()
    if os.name == "nt":
        production_root = Path(r"C:\DoAn_ChamCong_AI").resolve()
        if output_root == production_root or production_root in output_root.parents:
            raise ValueError("Sweep output is blocked inside the attendance production project")
    audit = audit_train_validation()
    runtime = environment_report(ROOT)
    cuda = runtime.get("cuda", {})
    batch = accumulation = None; free_gib = None
    if cuda.get("available"):
        free, _ = torch.cuda.mem_get_info()
        batch, accumulation, free_gib = choose_batch(free)
    state = "PREFLIGHT_READY_GPU" if cuda.get("available") else "PREFLIGHT_READY_CPU_NO_TRAINING"
    preflight = {"state": state, "run_id": run_id, "audit": audit, "runtime": runtime,
                 "free_vram_gib": free_gib, "initial_batch_size": batch,
                 "gradient_accumulation_steps": accumulation, "test_manifest_opened": False}
    if preflight_only:
        return preflight
    if not cuda.get("available"):
        raise RuntimeError("CUDA is unavailable. Sweep stopped before training; no CPU training was started.")
    from src.utils.io import read_jsonl
    from src.model.export import export_finetuned
    from src.evaluation.runner import evaluate_comparison, write_comparison
    from src.evaluation.charts import plot_comparison
    summary_path = output_root / "summary.json"
    chart_paths = []
    if summary_path.exists():
        old = json.loads(summary_path.read_text(encoding="utf-8"))
        if old.get("run_id") != run_id or old.get("test_manifest_opened") is not False:
            raise FileExistsError(f"Existing sweep results are preserved and do not match this run: {summary_path}")
        _write_csv_same_or_new(output_root / "comparison.csv", list(old["models"].values()))
        _write_same_or_new(output_root / "report.md", _make_report(old))
        for name, comparison in old["comparisons"].items():
            chart_dir = output_root / "charts" / name
            if not chart_dir.exists() or not any(chart_dir.iterdir()):
                chart_paths.extend(plot_comparison(comparison, chart_dir))
        _plot_histories(old["training"], old["models"], output_root, chart_paths)
        package = _package_results(output_root, old)
        return {"state": "EXISTING_RESULTS_PRESERVED", "summary_path": str(summary_path),
                "report": str(output_root / "report.md"), "package": package,
                "selected_model": old["selection"]["selected_model"]}

    split = ROOT / "dataset/digiface/splits"
    train_rows = read_jsonl(split / "train.jsonl"); validation_rows = read_jsonl(split / "validation.jsonl")
    train_records = {}; model_rows = {}; comparisons = {}; chart_paths = []
    for name, (template, stage, lr) in TRIALS.items():
        record = _train_one(name, template, stage, lr, run_id, output_root,
                            batch, accumulation)
        train_records[name] = record
        checkpoint = Path(record["training"]["checkpoint_best"]).resolve()
        checkpoint_hash = _sha(checkpoint)
        local_export_input = ROOT / "checkpoints/lr_sweep_exports" / run_id / f"{name}_best.pt"
        local_export_input.parent.mkdir(parents=True, exist_ok=True)
        if local_export_input.exists() and _sha(local_export_input) != checkpoint_hash:
            raise FileExistsError(f"Preserving different export input {local_export_input}")
        if not local_export_input.exists(): shutil.copy2(checkpoint, local_export_input)
        local_export = ROOT / "models/finetuned/lr_sweep" / run_id / f"{name}.onnx"
        export_report = local_export.with_name(f"{name}_export.json")
        if export_report.exists():
            exported = json.loads(export_report.read_text(encoding="utf-8"))
            if exported.get("checkpoint_sha256") != checkpoint_hash or exported.get("state") != "ONNX_EXPORT_VERIFIED":
                raise FileExistsError(f"Preserving incompatible ONNX export {local_export}")
        elif local_export.exists():
            raise FileExistsError(f"Preserving ONNX that has no parity report: {local_export}")
        else:
            export_finetuned(local_export_input, local_export, export_report, device="cpu")
        persisted_model = output_root / "models" / f"{name}.onnx"
        persisted_export_report = output_root / "models" / f"{name}_export.json"
        persisted_checkpoint = output_root / "checkpoints" / f"{name}_best.pt"
        for source, destination in ((local_export, persisted_model),
                                    (export_report, persisted_export_report),
                                    (checkpoint, persisted_checkpoint)):
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                if _sha(destination) != _sha(source):
                    raise FileExistsError(f"Preserving different prior result {destination}")
            else: shutil.copy2(source, destination)
        eval_dir = output_root / "validation" / name
        eval_json, eval_csv = eval_dir / "comparison.json", eval_dir / "comparison.csv"
        if eval_json.exists() or eval_csv.exists():
            if not eval_json.is_file():
                raise FileExistsError(f"Preserving comparison CSV without its JSON source: {eval_dir}")
            comparison = json.loads(eval_json.read_text(encoding="utf-8"))
            if comparison.get("finetuned_checkpoint_sha256") != checkpoint_hash or comparison.get("finetuned_onnx_sha256") != _sha(persisted_model):
                raise FileExistsError(f"Comparison belongs to a different model: {eval_json}")
            _write_csv_same_or_new(eval_csv, _comparison_rows(comparison))
        else:
            comparison = evaluate_comparison(
                ROOT / "models/original/buffalo_l/w600k_r50.onnx", checkpoint,
                split / "validation.jsonl", split / "validation.jsonl",
                ROOT / "dataset/digiface/processed_320", target_far=0.01,
                target_name="validation", device="cpu", batch_size=16,
                finetuned_onnx=persisted_model)
            comparison["finetuned_checkpoint_sha256"] = checkpoint_hash
            comparison["finetuned_onnx_sha256"] = _sha(persisted_model)
            comparison["test_manifest_opened"] = False
            eval_dir.mkdir(parents=True, exist_ok=True)
            write_comparison(comparison, eval_json, eval_csv)
        comparisons[name] = comparison
        chart_dir = output_root / "charts" / name
        chart_dir.mkdir(parents=True, exist_ok=True)
        if not chart_dir.exists() or not any(chart_dir.iterdir()):
            chart_paths.extend(plot_comparison(comparison, chart_dir))
        original = comparison["models"]["buffalo_original"]
        fine = comparison["models"]["buffalo_finetuned"]
        if "buffalo_original" not in model_rows:
            model_rows["buffalo_original"] = _row("buffalo_original", original,
                ROOT / "models/original/buffalo_l/w600k_r50.onnx")
        model_rows[name] = _row(name, fine, persisted_model)

    ranked = sorted(model_rows.values(), key=lambda row: (
        -1 if row["macro_f1"] is None else row["macro_f1"],
        -1 if row["open_set_accuracy"] is None else row["open_set_accuracy"],
        -(1 if row["far"] is None else row["far"])), reverse=True)
    winner = ranked[0]
    selection = {
        "primary_metric": "validation_macro_f1", "tie_breakers": ["open_set_accuracy", "lower FAR"],
        "selected_model": winner["model"],
        "reason": ("Buffalo-L gốc có điểm validation cao nhất; đề xuất giữ mô hình hiện tại."
                   if winner["model"] == "buffalo_original" else
                   "Mô hình này đứng đầu theo tiêu chí validation đã khóa; chỉ là lựa chọn nghiên cứu DigiFace."),
        "test_used": False,
    }
    summary = {
        "state": "VALIDATION_SWEEP_COMPLETED_NOT_FINAL_TESTED", "run_id": run_id,
        "audit": audit, "runtime": runtime, "initial_batch_size": batch,
        "gradient_accumulation_steps": accumulation, "effective_batch_size": EFFECTIVE_BATCH,
        "training": train_records, "comparisons": comparisons, "models": model_rows,
        "selection": selection, "test_manifest_opened": False, "test_used_for_selection": False,
        "test_status": "NOT_EVALUATED; prior DigiFace test is exploratory and not a new independent final test",
        "created_at_unix": time.time(),
    }
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "models").mkdir(exist_ok=True)
    csv_path = output_root / "comparison.csv"
    _write_csv_same_or_new(csv_path, list(model_rows.values()))
    report = _make_report(summary)
    report_path = output_root / "report.md"
    _write_same_or_new(report_path, report)
    _plot_histories(train_records, model_rows, output_root, chart_paths)
    _write_same_or_new(summary_path, json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    package = _package_results(output_root, summary)
    return {"state": summary["state"], "selected_model": winner["model"],
            "summary": str(summary_path), "comparison_csv": str(csv_path),
            "report": str(report_path), "charts": chart_paths, "package": package,
            "models": model_rows, "test_manifest_opened": False}


def _row(name: str, item: dict, model_path: Path) -> dict:
    metric, timing = item["target_metrics"], item["embedding_timing"]
    unknown_count = metric["unknown_probe_count"]
    return {
        "model": name, "threshold": item["validation_threshold"]["threshold"],
        "known_accuracy": metric["known_identification_accuracy"],
        "open_set_accuracy": metric["open_set_identification_accuracy"],
        "far": metric["unknown_false_accept_rate"], "frr": metric["known_false_reject_rate"],
        "misidentification": metric["known_identity_misidentification_rate"],
        "unknown_rejection": metric["unknown_correct_rejection_count"] / unknown_count if unknown_count else None,
        "macro_precision": metric["classification_metrics"]["macro_precision"],
        "macro_recall": metric["classification_metrics"]["macro_recall"],
        "macro_f1": metric["classification_metrics"]["macro_f1"],
        "known_probes": metric["known_probe_count"], "unknown_probes": unknown_count,
        "no_decision_count": metric["no_decision_count"],
        "embedding_ms_mean": timing["embedding_time_per_image_ms_mean"],
        "embedding_ms_p95": timing["embedding_time_per_image_ms_p95"],
        "matching_ms_per_probe": item["matching_time_per_probe_ms"],
        "model_bytes": model_path.stat().st_size, "model_sha256": _sha(model_path),
    }


def _make_report(summary: dict) -> str:
    lines = ["# ArcFace DigiFace A/B/C — Validation result", "",
             f"Run `{summary['run_id']}`. State: **{summary['state']}**.", "",
             "All runs start from the verified original Buffalo-L weights and use the same seed, 4,309 Train images/60 identities, 60 Validation rows and preprocessing. Each model creates its own Gallery embeddings and its own validation-calibrated threshold with MAX Cosine.", "",
             "Test was not opened. The previously viewed DigiFace Test remains exploratory and is not an independent final test.", "",
             "| Model | Known acc. | Open-set acc. | FAR | FRR | Mis-ID | Macro-F1 | Threshold | Embed ms/image | Match ms/probe | MiB |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in summary["models"].values():
        fmt = lambda x: "N/A" if x is None else f"{x:.4f}"
        lines.append("| " + " | ".join((row["model"], fmt(row["known_accuracy"]), fmt(row["open_set_accuracy"]),
                     fmt(row["far"]), fmt(row["frr"]), fmt(row["misidentification"]), fmt(row["macro_f1"]),
                     fmt(row["threshold"]), fmt(row["embedding_ms_mean"]), fmt(row["matching_ms_per_probe"]),
                     f"{row['model_bytes'] / 1048576:.2f}")) + " |")
    lines.extend(["", "## Huấn luyện A/B/C", "",
                  "| Cấu hình | Stage | LR backbone | LR ArcFace head | Epoch chọn | Optimizer steps | Batch hiệu dụng | Loss cuối | Tensor backbone đổi |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|"])
    for name, record in summary["training"].items():
        training = record["training"]
        config = record.get("config") or {}
        history = training.get("history", [])
        last_loss = history[-1].get("training_loss") if history else None
        changed = training.get("parameter_change_summary", {}).get("changed_parameter_tensors")
        lines.append(f"| {name} | {config.get('train_from', 'N/A')} | {training.get('backbone_learning_rate', 'N/A')} | {training.get('arcface_head_learning_rate', 'N/A')} | {training.get('selected_epoch', 'N/A')} | {training.get('optimizer_steps', 'N/A')} | {training.get('effective_batch_size', 'N/A')} | {last_loss if last_loss is not None else 'N/A'} | {changed if changed is not None else 'N/A'} |")
    selected = summary["selection"]
    lines.extend(["", "Selection is based on validation Macro-F1, then open-set accuracy, then lower FAR.",
                  f"Selected: **{selected['selected_model']}** — {selected['reason']}", "",
                  "DigiFace contains synthetic identities and only a small evaluation set (30 known and 15 unknown probes). It does not establish employee/webcam performance. FAR/FRR are uncertain at this sample size. No model is integrated into production.", "",
                  "All metrics are generated by `scripts/run_lr_sweep.py`; source is `summary.json`, `comparison.csv`, validation charts and per-candidate confusion matrices.", ""])
    return "\n".join(lines)


def _plot_histories(records: dict, rows: dict, output: Path, paths: list[str]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    directory = output / "charts"; directory.mkdir(parents=True, exist_ok=True)
    loss_path = directory / "training_loss_validation_macro_f1.png"
    if not loss_path.exists():
        fig, axes = plt.subplots(1, 2, figsize=(13, 5))
        for name, record in records.items():
            history = record["training"].get("history", [])
            axes[0].plot([x["epoch"] for x in history], [x["training_loss"] for x in history], marker="o", label=name)
            valid = [x for x in history if x.get("validation_macro_f1") is not None]
            axes[1].plot([x["epoch"] for x in valid], [x["validation_macro_f1"] for x in valid], marker="o", label=name)
        axes[0].set(title="Training ArcFace Loss", xlabel="Epoch", ylabel="Loss")
        axes[1].set(title="Validation Macro-F1", xlabel="Epoch", ylabel="Macro-F1", ylim=(0, 1))
        for axis in axes: axis.grid(alpha=.25); axis.legend(fontsize=8)
        fig.tight_layout(); fig.savefig(loss_path, dpi=160); plt.close(fig)
    paths.append(str(loss_path))
    compare_path = directory / "validation_model_comparison.png"
    if not compare_path.exists():
        names = list(rows); x = list(range(len(names))); width = .24
        fig, axis = plt.subplots(figsize=(10, 5))
        for i, field in enumerate(("known_accuracy", "open_set_accuracy", "macro_f1")):
            axis.bar([v + (i - 1) * width for v in x], [rows[name][field] for name in names], width, label=field)
        axis.set_xticks(x, names, rotation=20, ha="right"); axis.set_ylim(0, 1); axis.grid(axis="y", alpha=.25); axis.legend()
        fig.tight_layout(); fig.savefig(compare_path, dpi=160); plt.close(fig)
    paths.append(str(compare_path))


def _persist_candidate_artifacts(output: Path, name: str, onnx: Path,
                                  export_report: Path, checkpoint: Path) -> tuple[Path, Path, Path]:
    destinations = (
        (onnx, output / "models" / f"{name}.onnx"),
        (export_report, output / "models" / f"{name}_export.json"),
        (checkpoint, output / "checkpoints" / f"{name}_best.pt"),
    )
    for source, destination in destinations:
        if not source.is_file():
            raise FileNotFoundError(f"Missing candidate artifact: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if _sha(destination) != _sha(source):
                raise FileExistsError(f"Different artifact preserved: {destination}")
        else:
            shutil.copy2(source, destination)
    return tuple(destination for _, destination in destinations)


def _package_results(output: Path, summary: dict) -> dict:
    import hashlib
    import zipfile
    package = output / f"pbl4_arcface_lr_sweep_{summary['run_id']}_results.zip"
    if package.exists():
        return {"state": "EXISTING_PRESERVED", "path": str(package), "sha256": _sha(package), "bytes": package.stat().st_size}
    files = []
    for name, record in summary["training"].items():
        checkpoint = Path(record["training"]["checkpoint_best"])
        model = output / "models" / f"{name}.onnx"
        export_report = output / "models" / f"{name}_export.json"
        if not checkpoint.is_file() or not model.is_file() or not export_report.is_file():
            raise FileNotFoundError(f"Missing package artifact for {name}")
        files.extend([(checkpoint, f"checkpoints/{name}_best.pt"),
                      (model, f"models/{name}.onnx"),
                      (export_report, f"models/{name}_export.json")])
    for rel in ("summary.json", "comparison.csv", "report.md"):
        path = output / rel
        if path.is_file(): files.append((path, rel))
    for folder in ("charts", "validation", "candidates"):
        base = output / folder
        if base.exists():
            for path in base.rglob("*"):
                if not path.is_file() or (path.suffix == ".pt" and path.name != "best.pt"): continue
                files.append((path, path.relative_to(output).as_posix()))
    unique = {arc: path for path, arc in files}
    manifest = {"contains_raw_dataset": False, "test_used_for_selection": False,
                "files": [{"path": arc, "bytes": path.stat().st_size, "sha256": _sha(path)} for arc, path in sorted(unique.items())]}
    import uuid
    temporary = package.with_name(f".{package.name}.staging-{uuid.uuid4().hex}")
    with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for arc, path in sorted(unique.items()): archive.write(path, arc)
        archive.writestr("RESULTS_MANIFEST.json", json.dumps(manifest, indent=2))
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip(): raise ValueError("Generated result package failed CRC check")
    temporary.replace(package)
    return {"state": "PACKAGE_VERIFIED", "path": str(package), "sha256": _sha(package), "bytes": package.stat().st_size}


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlled Buffalo ArcFace A/B/C LR sweep; validation only")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/lr_sweep")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", args.run_id): parser.error("Invalid run-id")
    output = args.output_dir.resolve()
    audit = audit_train_validation()
    from src.utils.environment import environment_report
    runtime = environment_report(ROOT)
    cuda = bool(runtime.get("cuda", {}).get("available"))
    batch = accumulation = free_gib = None
    if cuda:
        free, _ = torch.cuda.mem_get_info(); batch, accumulation, free_gib = choose_batch(free)
    if args.preflight_only:
        print(json.dumps({"state": "PREFLIGHT_READY_GPU" if cuda else "PREFLIGHT_READY_CPU_NO_TRAINING",
                          "run_id": args.run_id, "dataset_and_weights": audit, "runtime": runtime,
                          "free_vram_gib": free_gib, "batch_size": batch,
                          "gradient_accumulation_steps": accumulation, "test_manifest_opened": False},
                         ensure_ascii=False, indent=2))
        return 0
    if not cuda: raise RuntimeError("CUDA unavailable: sweep stopped before training; no CPU training was started")
    output.mkdir(parents=True, exist_ok=True)
    from src.utils.io import read_jsonl
    from src.model.export import export_finetuned
    from src.evaluation.runner import evaluate_comparison, write_comparison
    from src.evaluation.charts import plot_comparison
    split = ROOT / "dataset/digiface/splits"
    training = {}; comparisons = {}; models = {}; chart_paths = []
    for name, (template, stage, lr) in TRIALS.items():
        record = _train_one(name, template, stage, lr, args.run_id, output, batch, accumulation)
        training[name] = record
        checkpoint = Path(record["training"]["checkpoint_best"]).resolve()
        export_input = ROOT / "checkpoints/lr_sweep_exports" / args.run_id / f"{name}_best.pt"
        export_input.parent.mkdir(parents=True, exist_ok=True)
        if export_input.exists() and _sha(export_input) != _sha(checkpoint): raise FileExistsError(f"Preserving {export_input}")
        if not export_input.exists(): shutil.copy2(checkpoint, export_input)
        onnx = ROOT / "models/finetuned/lr_sweep" / args.run_id / f"{name}.onnx"
        export_report = onnx.with_name(f"{name}_export.json")
        if export_report.exists():
            report = json.loads(export_report.read_text(encoding="utf-8"))
            if report.get("checkpoint_sha256") != _sha(checkpoint): raise FileExistsError(f"Mismatched export report {export_report}")
        elif onnx.exists(): raise FileExistsError(f"Preserving unverified ONNX {onnx}")
        else: export_finetuned(export_input, onnx, export_report, device="cpu")
        persisted_onnx, persisted_export_report, persisted_checkpoint = _persist_candidate_artifacts(
            output, name, onnx, export_report, checkpoint)
        eval_dir = output / "validation" / name
        eval_json, eval_csv = eval_dir / "comparison.json", eval_dir / "comparison.csv"
        comparison = evaluate_comparison(
            ROOT / "models/original/buffalo_l/w600k_r50.onnx", checkpoint,
            split / "validation.jsonl", split / "validation.jsonl",
            ROOT / "dataset/digiface/processed_320", target_far=.01,
            target_name="validation", device="cpu", batch_size=16, finetuned_onnx=persisted_onnx)
        comparison["finetuned_checkpoint_sha256"] = _sha(checkpoint)
        comparison["finetuned_onnx_sha256"] = _sha(persisted_onnx)
        comparison["test_manifest_opened"] = False
        eval_dir.mkdir(parents=True, exist_ok=True)
        write_comparison(comparison, eval_json, eval_csv)
        comparisons[name] = comparison
        charts = output / "charts" / name
        chart_paths.extend(plot_comparison(comparison, charts))
        original = comparison["models"]["buffalo_original"]
        fine = comparison["models"]["buffalo_finetuned"]
        if "buffalo_original" not in models:
            models["buffalo_original"] = _row("buffalo_original", original, ROOT / "models/original/buffalo_l/w600k_r50.onnx")
        models[name] = _row(name, fine, persisted_onnx)
    ranked = sorted(models.values(), key=lambda r: (r["macro_f1"] or -1, r["open_set_accuracy"] or -1, -(r["far"] or 0)), reverse=True)
    winner = ranked[0]
    selection = {"primary_metric": "validation_macro_f1", "tie_breakers": ["open_set_accuracy", "lower FAR"],
                 "selected_model": winner["model"], "test_used": False,
                 "reason": "Buffalo gốc dẫn đầu validation; giữ nguyên production." if winner["model"] == "buffalo_original" else "Đứng đầu theo validation, chỉ là lựa chọn nghiên cứu DigiFace."}
    summary = {"state": "VALIDATION_SWEEP_COMPLETED_NOT_FINAL_TESTED", "run_id": args.run_id,
               "dataset_and_weights": audit, "runtime": runtime, "initial_batch_size": batch,
               "gradient_accumulation_steps": accumulation, "effective_batch_size": EFFECTIVE_BATCH,
               "training": training, "comparisons": comparisons, "models": models,
               "selection": selection, "test_manifest_opened": False, "test_used_for_selection": False,
               "test_status": "NOT_EVALUATED; previous test results are exploratory",
               "created_at_unix": time.time()}
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "comparison.csv"
    with csv_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(next(iter(models.values())))); writer.writeheader(); writer.writerows(models.values())
    from src.utils.io import write_json_atomic
    write_json_atomic(output / "summary.json", summary)
    report_path = output / "report.md"; _write_same_or_new(report_path, _make_report(summary))
    _plot_histories(training, models, output, chart_paths)
    package = _package_results(output, summary)
    print(json.dumps({"state": summary["state"], "selected_model": winner["model"],
                      "summary": str(output / "summary.json"), "comparison_csv": str(csv_path),
                      "report": str(report_path), "charts": chart_paths, "package": package,
                      "test_manifest_opened": False}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
