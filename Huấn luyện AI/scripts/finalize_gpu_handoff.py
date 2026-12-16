from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def _resolve(value: str | Path) -> Path:
    path = Path(value)
    result = path.resolve() if path.is_absolute() else (ROOT / path).resolve()
    if ROOT.resolve() not in result.parents:
        raise ValueError(f"GPU handoff artifact must remain inside this project: {result}")
    return result


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(path)
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fmt(value, digits=4) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _metric_row(name: str, model: dict) -> list[str]:
    metrics = model.get("target_metrics", {})
    timing = model.get("embedding_timing", {})
    return [name, _fmt(model.get("validation_threshold", {}).get("threshold")),
            _fmt(metrics.get("known_identification_accuracy")),
            _fmt(metrics.get("unknown_false_accept_rate")),
            _fmt(metrics.get("known_false_reject_rate")),
            _fmt(metrics.get("known_identity_misidentification_rate")),
            _fmt(metrics.get("open_set_identification_accuracy")),
            _fmt(metrics.get("no_decision_rate")),
            _fmt(timing.get("embedding_time_per_image_ms_mean"), 3),
            _fmt(model.get("matching_time_per_probe_ms"), 3),
            _fmt(model.get("inference_model_bytes") or model.get("checkpoint_bytes"))]


def _add_file(files: dict[str, Path], archive_name: str, source: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"Required GPU run artifact is missing: {source}")
    pure = PurePosixPath(archive_name)
    if pure.is_absolute() or ".." in pure.parts or "\\" in archive_name:
        raise ValueError(f"Unsafe handoff archive path: {archive_name}")
    if archive_name in files:
        raise ValueError(f"Duplicate handoff path: {archive_name}")
    files[archive_name] = source


def finalize(run_id: str, train_config_path: str | Path, evaluation_config_path: str | Path,
             training_summary_path: str | Path, comparison_json_path: str | Path,
             comparison_csv_path: str | Path, export_report_path: str | Path,
             parity_report_path: str | Path, test_state: str = "SKIPPED",
             test_json_path: str | Path | None = None, test_reason: str = "",
             dataset_audit_path: str | Path | None = None,
             selection_decision_path: str | Path | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("run_id may contain only letters, digits, underscore, and hyphen")
    if test_state not in {"SKIPPED", "EXPLORATORY", "BLOCKED"}:
        raise ValueError("test_state must be SKIPPED, EXPLORATORY, or BLOCKED")
    train_config_path = _resolve(train_config_path)
    evaluation_config_path = _resolve(evaluation_config_path)
    training_summary_path = _resolve(training_summary_path)
    comparison_json_path = _resolve(comparison_json_path)
    comparison_csv_path = _resolve(comparison_csv_path)
    export_report_path = _resolve(export_report_path)
    parity_report_path = _resolve(parity_report_path)
    if dataset_audit_path is None:
        raise ValueError("A persisted real-data dataset audit is required")
    dataset_audit_path = _resolve(dataset_audit_path)
    dataset_audit = _read_json(dataset_audit_path)
    selection_decision = None
    if selection_decision_path is not None:
        selection_decision_path = _resolve(selection_decision_path)
        selection_decision = _read_json(selection_decision_path)
        if selection_decision.get("state") != "MODEL_SELECTION_FROZEN":
            raise ValueError("A validation-only model-selection record is required")
        if selection_decision.get("selected_model") not in {"buffalo_original", "buffalo_finetuned"}:
            raise ValueError("Model-selection record contains an invalid selected_model")
        if selection_decision.get("test_used_for_selection") is not False:
            raise ValueError("Model-selection record must prove that test was not used")
        if selection_decision.get("validation_comparison_sha256") != _sha256(_resolve(comparison_json_path)):
            raise ValueError("Model-selection record does not match the final validation comparison")
    if (dataset_audit.get("aligned_images") != 7182 or dataset_audit.get("identities") != 100
            or dataset_audit.get("train_images") != 4309 or dataset_audit.get("train_identities") != 60
            or dataset_audit.get("identity_path_hash_disjoint") is not True):
        raise ValueError("Dataset audit does not match the verified DigiFace split")
    train_config = _read_json_or_yaml(train_config_path)
    evaluation_config = _read_json_or_yaml(evaluation_config_path)
    training = _read_json(training_summary_path)
    comparison = _read_json(comparison_json_path)
    export = _read_json(export_report_path)
    parity = _read_json(parity_report_path)
    if training.get("state") != "FINE_TUNING_COMPLETED" or training.get("training_was_run_on_real_data") is not True:
        raise ValueError("A real-data completed training summary is required")
    if not str(training.get("device_used", "")).startswith("cuda"):
        raise ValueError("This GPU handoff finalizer requires a training run that actually used CUDA")
    if int(training.get("optimizer_steps", 0)) <= 0:
        raise ValueError("Training summary has no optimizer updates")
    changes = training.get("parameter_change_summary", {})
    if int(changes.get("changed_parameter_tensors", 0)) <= 0:
        raise ValueError("Training summary does not prove backbone parameter updates")
    if int(training.get("training_image_count", 0)) <= 0:
        raise ValueError("Training summary has no real training images")
    if comparison.get("state") != "EVALUATED" or comparison.get("target_split") != "validation":
        raise ValueError("A validation comparison is required for handoff finalization")
    if comparison.get("threshold_calibrated_on") != "validation only" or comparison.get("test_used_for_selection") is not False:
        raise ValueError("Validation selection/threshold provenance is invalid")
    if not {"buffalo_original", "buffalo_finetuned"}.issubset(comparison.get("models", {})):
        raise ValueError("Validation comparison must include Buffalo original and fine-tuned models")
    if export.get("state") != "ONNX_EXPORT_VERIFIED":
        raise ValueError("Verified ONNX export report is required")
    if parity.get("state") != "REAL_IMAGE_ONNX_PARITY_VERIFIED":
        raise ValueError("Real-image ONNX/PyTorch parity report is required")
    if parity.get("checkpoint_sha256") != export.get("checkpoint_sha256"):
        raise ValueError("Real-image parity and export reports reference different checkpoints")

    best_checkpoint = _resolve(training["checkpoint_best"])
    latest_checkpoint = _resolve(training["checkpoint_latest"])
    if _sha256(best_checkpoint) != export.get("checkpoint_sha256"):
        raise ValueError("Exported ONNX does not come from the selected best checkpoint")
    onnx_path = _resolve(export["output_path"])
    if not onnx_path.is_file() or _sha256(onnx_path) != export.get("output_sha256"):
        raise ValueError("Exported ONNX is missing or has a changed hash")
    if _sha256(latest_checkpoint) == "":
        raise ValueError("Latest checkpoint is unreadable")
    test_json = _resolve(test_json_path) if test_json_path else None
    if test_state == "EXPLORATORY":
        if test_json is None:
            raise ValueError("EXPLORATORY state requires a real test result JSON")
        test_result = _read_json(test_json)
        if test_result.get("state") != "EVALUATED" or test_result.get("target_split") != "test":
            raise ValueError("Exploratory test JSON is not a completed test evaluation")
    elif test_json is not None:
        raise ValueError("A test result may only be included when test_state=EXPLORATORY")

    checkpoint = _resolve(training_summary_path)
    epochs_csv = _resolve(Path(train_config["log_dir"]) / f"{training['run_id']}_epochs.csv")
    train_chart_root = _resolve(train_config["chart_dir"])
    loss_chart = train_chart_root / f"{training['run_id']}_loss.png"
    validation_chart = train_chart_root / f"{training['run_id']}_validation.png"
    comparison_chart_root = _resolve(evaluation_config["chart_dir"]) / f"{run_id}_validation"
    required_charts = [loss_chart, validation_chart]
    comparison_charts = sorted(comparison_chart_root.glob("*.png"))
    if not comparison_charts:
        raise FileNotFoundError(f"Validation comparison charts are missing: {comparison_chart_root}")
    for path in required_charts:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Training chart missing/empty: {path}")

    result_dir = ROOT / "results" / "gpu_runs" / run_id
    report_dir = ROOT / "reports" / "gpu_runs"
    report_path = report_dir / f"{run_id}_GPU_REPORT.md"
    output_zip = ROOT / "results" / "handoffs" / f"pbl4_arcface_gpu_{run_id}.zip"
    for path in (result_dir, report_path, output_zip):
        if path.exists():
            raise FileExistsError(f"Preserving existing run artifact: {path}")

    models = comparison["models"]
    lines = [
        f"# Báo cáo bàn giao huấn luyện GPU PBL4 — {run_id}", "",
        "## Trạng thái", "",
        "- Huấn luyện: **ĐÃ CHẠY THẬT TRÊN GPU** theo summary và checkpoint được kiểm tra.",
        "- Đánh giá mô hình: **validation**; ngưỡng được hiệu chỉnh trên validation.",
        "- ONNX: **đã xuất và kiểm tra parity trên ảnh DigiFace thật**.",
        f"- Tập test: **{test_state}**. DigiFace test trước đó đã được xem; mọi số liệu test trong gói (nếu có) chỉ là thăm dò, không phải đánh giá cuối độc lập.",
        "- Đây không phải bằng chứng chất lượng trên nhân viên/webcam thực tế; DigiFace là ảnh tổng hợp.", "",
        "## Huấn luyện", "",
        f"- Thiết bị: `{training.get('device_used')}`; runtime: `{json.dumps(training.get('runtime', {}), ensure_ascii=False)}`",
        f"- GPU/runtime: `{json.dumps(training.get('runtime', {}).get('cuda', {}), ensure_ascii=False)}`; hardware `{json.dumps(training.get('runtime', {}).get('hardware', {}), ensure_ascii=False)}`",
        f"- DigiFace audit: {dataset_audit.get('aligned_images')} crops/{dataset_audit.get('identities')} IDs; Train {dataset_audit.get('train_images')} ảnh/{dataset_audit.get('train_identities')} IDs; Validation {dataset_audit.get('validation_rows')} rows/{dataset_audit.get('validation_identities')} IDs; Test {dataset_audit.get('test_rows')} rows/{dataset_audit.get('test_identities')} IDs.",
        f"- Danh tính train: {training.get('identity_count')}; ảnh train: {training.get('training_image_count')}",
        f"- Mô hình khuyến nghị theo validation: **{selection_decision.get('selected_model') if selection_decision else 'chưa có bản ghi chọn mô hình'}**.",
        f"- Tiêu chí chọn: `{selection_decision.get('selection_rule') if selection_decision else 'N/A'}`; test dùng để chọn: `{selection_decision.get('test_used_for_selection') if selection_decision else 'N/A'}`.",
        f"- Tối đa {train_config.get('epochs')} epoch; optimizer {train_config.get('optimizer')}; LR {train_config.get('learning_rate')}; weight decay {train_config.get('weight_decay')}; scheduler {train_config.get('scheduler')}; fine-tune {train_config.get('freeze_mode')} từ {train_config.get('train_from')}; early stopping patience {train_config.get('early_stopping_patience')}.",
        f"- Số optimizer step: {training.get('optimizer_steps')}; epoch checkpoint tốt nhất: {training.get('selected_epoch')}",
        f"- Batch {train_config.get('batch_size')} × accumulation {train_config.get('gradient_accumulation_steps')}; effective batch {training.get('effective_batch_size')}; mixed precision: {training.get('mixed_precision_enabled')}",
        f"- Thời gian: {_fmt(training.get('training_elapsed_seconds'), 1)} giây; backbone tensor thay đổi: {changes.get('changed_parameter_tensors')}/{changes.get('parameter_tensor_count')}",
        f"- Loss cuối: `{_fmt(training.get('history', [{}])[-1].get('training_loss') if training.get('history') else None, 6)}`; loss/epoch xem trong CSV và biểu đồ đính kèm.",
        "", "## So sánh validation", "",
        "| Mô hình | Ngưỡng validation | Known accuracy | FAR unknown | FRR known | Nhầm danh tính | Open-set accuracy | No-decision | Embedding ms/ảnh | Matching ms/probe | Dung lượng model (byte) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ("buffalo_original", "buffalo_finetuned"):
        lines.append("| " + " | ".join(_metric_row(name, models[name])) + " |")
    lines += ["", f"- Probe validation: {models['buffalo_original'].get('target_metrics', {}).get('probe_count')} cho mỗi model; mỗi model tạo embedding gallery riêng.",
              "- Các mẫu số, prediction theo probe và lỗi embedding nằm trong JSON comparison. Tập nhỏ nên ngưỡng và rates có bất định cao.",
              "", "## Tập test", ""]
    if test_state == "EXPLORATORY":
        test_result = _read_json(test_json)
        lines.append("Kết quả bên dưới chỉ là **thăm dò trên test DigiFace đã được xem trước**; không được dùng để chỉnh cấu hình hay tuyên bố generalization cuối cùng.")
        for name in ("buffalo_original", "buffalo_finetuned"):
            metric = test_result.get("models", {}).get(name, {}).get("target_metrics", {})
            lines.append(f"- `{name}`: probe={metric.get('probe_count')}, known accuracy={_fmt(metric.get('known_identification_accuracy'))}, unknown FAR={_fmt(metric.get('unknown_false_accept_rate'))}, known FRR={_fmt(metric.get('known_false_reject_rate'))}.")
    elif test_state == "BLOCKED":
        lines.append(f"Test không chạy được: {test_reason or 'lock/evaluation bị chặn'}. Không có metric test trong gói.")
    else:
        lines.append("Không chạy test trong handoff này. Cần một tập độc lập mới cho đánh giá khoa học cuối vì tập test cũ đã được xem.")
    lines += ["", "## Giới hạn và quyền sử dụng", "",
              "Dữ liệu DigiFace được dùng theo xác nhận R-UDA của nhóm cho nghiên cứu học thuật phi thương mại. R-UDA cấm dùng dữ liệu/kết quả cho offering thương mại hoặc cải thiện sản phẩm/dịch vụ; phân phối lại cần attribution và ràng buộc người nhận theo R-UDA. Gói kết quả không chứa ảnh dataset và chưa được tải lên dịch vụ bên ngoài.",
              "GPU Colab, runtime, VRAM và mức sẵn có thay đổi theo phiên; cấu hình hardware được ghi trong summary/environment.",
              "Mô hình kết quả chưa được tích hợp vào AI1 production. Gallery và threshold phải được tạo lại riêng trước khi xem xét tích hợp.",
              "", "## Resume", "",
              "Trong một runtime mới, người dùng phải chủ động cung cấp lại code ZIP, dataset ZIP và gói kết quả này. Notebook xác minh hash; nếu tìm thấy cả `latest.pt` và `best.pt`, nó tiếp tục từ latest và giữ best validation cũ.", ""]
    report_text = "\n".join(lines)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_text, encoding="utf-8")

    files: dict[str, Path] = {}
    _add_file(files, "resume/checkpoints/best.pt", best_checkpoint)
    _add_file(files, "resume/checkpoints/latest.pt", latest_checkpoint)
    _add_file(files, "models/iresnet50_arcface.onnx", onnx_path)
    _add_file(files, "configs/train.yaml", train_config_path)
    _add_file(files, "configs/evaluation.yaml", evaluation_config_path)
    _add_file(files, "reports/training_summary.json", training_summary_path)
    _add_file(files, "results/training_epochs.csv", epochs_csv)
    _add_file(files, "results/charts/training_loss.png", loss_chart)
    _add_file(files, "results/charts/validation_history.png", validation_chart)
    _add_file(files, "results/validation_comparison.json", comparison_json_path)
    _add_file(files, "results/validation_comparison.csv", comparison_csv_path)
    _add_file(files, "reports/onnx_export_report.json", export_report_path)
    _add_file(files, "reports/onnx_real_image_parity.json", parity_report_path)
    _add_file(files, "results/dataset_audit.json", dataset_audit_path)
    if selection_decision_path is not None:
        _add_file(files, "results/model_selection.json", selection_decision_path)
    _add_file(files, "reports/GPU_REPORT.md", report_path)
    for index, chart in enumerate(comparison_charts, 1):
        _add_file(files, f"results/charts/validation_comparison_{index}_{chart.name}", chart)
    if test_state == "EXPLORATORY":
        _add_file(files, "results/exploratory_test_comparison.json", test_json)
        lock_path = _resolve(evaluation_config["test_lock"])
        if lock_path.is_file():
            _add_file(files, "reports/test_selection_lock.json", lock_path)
    manifest = {"bundle_type": "GPU_RESULTS_HANDOFF", "project": "PBL4_ArcFace_Training",
                "run_id": run_id, "test_state": test_state, "training_was_run_on_real_data": True,
                "automatic_upload": False,
                "files": [{"path": name, "bytes": path.stat().st_size, "sha256": _sha256(path)}
                          for name, path in sorted(files.items())]}
    result_dir.mkdir(parents=True, exist_ok=False)
    report_copy = result_dir / report_path.name
    report_copy.write_text(report_text, encoding="utf-8")
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_zip.with_name(f".{output_zip.name}.staging")
    try:
        if temporary.exists():
            raise FileExistsError(temporary)
        with zipfile.ZipFile(temporary, "x", allowZip64=True, compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for archive_name, source in sorted(files.items()):
                method = zipfile.ZIP_STORED if source.suffix.lower() in {".pt", ".onnx", ".png"} else zipfile.ZIP_DEFLATED
                archive.write(source, archive_name, compress_type=method)
            archive.writestr("GPU_HANDOFF_MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        if zipfile.ZipFile(temporary).testzip() is not None:
            raise ValueError("GPU result handoff ZIP failed CRC validation")
        if output_zip.exists():
            raise FileExistsError(output_zip)
        os.replace(temporary, output_zip)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
    return {"state": "GPU_HANDOFF_READY", "run_id": run_id,
            "report_path": str(report_path), "report_copy": str(report_copy),
            "zip_path": str(output_zip), "zip_bytes": output_zip.stat().st_size,
            "zip_sha256": _sha256(output_zip), "file_count": len(files),
            "test_state": test_state, "automatic_upload": False}


def _read_json_or_yaml(path: Path) -> dict:
    if path.suffix.lower() in {".yaml", ".yml"}:
        import yaml
        result = yaml.safe_load(path.read_text(encoding="utf-8"))
    else:
        result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError(f"Configuration must be a mapping: {path}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and locally package actual GPU ArcFace run outputs")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--train-config", required=True)
    parser.add_argument("--evaluation-config", required=True)
    parser.add_argument("--training-summary", required=True)
    parser.add_argument("--comparison-json", required=True)
    parser.add_argument("--comparison-csv", required=True)
    parser.add_argument("--export-report", required=True)
    parser.add_argument("--parity-report", required=True)
    parser.add_argument("--test-state", choices=("SKIPPED", "EXPLORATORY", "BLOCKED"), default="SKIPPED")
    parser.add_argument("--test-json")
    parser.add_argument("--test-reason", default="")
    parser.add_argument("--dataset-audit", required=True)
    parser.add_argument("--selection-decision")
    args = parser.parse_args()
    result = finalize(args.run_id, args.train_config, args.evaluation_config,
                      args.training_summary, args.comparison_json, args.comparison_csv,
                      args.export_report, args.parity_report, args.test_state,
                      args.test_json, args.test_reason, args.dataset_audit,
                      args.selection_decision)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
