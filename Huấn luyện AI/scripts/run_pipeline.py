from __future__ import annotations

import argparse
import hashlib
import datetime as dt
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import load_yaml
from src.utils.environment import environment_report
from src.utils.io import sha256_file
from src.evaluation.test_lock import verify_test_lock


def _rooted(value: str | Path) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else ROOT / path).resolve()


def _state(path: Path, expected: str | tuple[str, ...]) -> bool:
    if not path.is_file():
        return False
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    allowed = (expected,) if isinstance(expected, str) else expected
    return value.get("state") in allowed


def _test_source_fingerprint() -> str:
    files = []
    for folder in (ROOT / "src", ROOT / "scripts", ROOT / "tests", ROOT / "configs"):
        if folder.is_dir():
            files.extend(path for path in folder.rglob("*") if path.is_file() and
                         not path.is_symlink() and path.suffix.lower() in {".py", ".yaml", ".yml"})
    notebook = ROOT / "notebooks/digiface_arcface_colab_gpu.ipynb"
    if notebook.is_file():
        files.append(notebook)
    digest = hashlib.sha256()
    for path in sorted(set(files), key=lambda item: item.relative_to(ROOT).as_posix()):
        relative = path.relative_to(ROOT).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest()


def _discover_pilot() -> str | None:
    candidates = []
    root = ROOT / "checkpoints/cpu_pilot"
    if not root.is_dir():
        return None
    for checkpoint in root.glob("*/best.pt"):
        run_id = checkpoint.parent.name
        metric_dir = ROOT / "results/metrics/cpu_pilot" / run_id
        summaries = list(metric_dir.glob("*_training.json"))
        if checkpoint.stat().st_size > 1_000_000 and any(
            _state(summary, "FINE_TUNING_COMPLETED") for summary in summaries
        ):
            candidates.append((checkpoint.stat().st_mtime, run_id))
    return max(candidates)[1] if candidates else None


def _pilot_complete(run_id: str) -> bool:
    checkpoint = ROOT / "checkpoints/cpu_pilot" / run_id / "best.pt"
    metric_dir = ROOT / "results/metrics/cpu_pilot" / run_id
    return checkpoint.is_file() and checkpoint.stat().st_size > 1_000_000 and any(
        _state(path, "FINE_TUNING_COMPLETED") for path in metric_dir.glob("*_training.json")
    )


class Pipeline:
    def __init__(self, pipeline_id: str):
        self.pipeline_id = pipeline_id
        self.records: list[dict] = []
        self.log_root = ROOT / "results/logs/pipeline"
        self.log_root.mkdir(parents=True, exist_ok=True)

    def stage(self, name: str, command: list[str] | None = None,
              expected_json: Path | None = None,
              expected_states: str | tuple[str, ...] | None = None,
              prerequisites: bool = True, outputs: list[Path] | None = None) -> bool:
        outputs = outputs or ([expected_json] if expected_json else [])
        if not prerequisites:
            self.records.append({"stage": name, "state": "BLOCKED",
                                 "reason": "one or more prerequisites did not pass"})
            return False
        if expected_json is not None and expected_json.exists():
            if expected_states and _state(expected_json, expected_states):
                if all(path is None or path.exists() for path in outputs):
                    self.records.append({"stage": name, "state": "SKIPPED",
                                         "reason": "valid result already exists; preserved",
                                         "outputs": [str(path) for path in outputs if path]})
                    return True
            self.records.append({"stage": name, "state": "BLOCKED",
                                 "reason": "existing result is invalid or incomplete; preserved",
                                 "output": str(expected_json)})
            return False
        if command is None:
            self.records.append({"stage": name, "state": "FAIL", "reason": "no command provided"})
            return False
        log_path = self.log_root / f"{self.pipeline_id}_{name}.log"
        if log_path.exists():
            self.records.append({"stage": name, "state": "BLOCKED",
                                 "reason": "pipeline log path already exists; refusing to overwrite",
                                 "log": str(log_path)})
            return False
        started = time.perf_counter()
        try:
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace")
            with log_path.open("x", encoding="utf-8") as stream:
                stream.write("COMMAND: " + subprocess.list2cmdline(command) + "\n")
                stream.write("RETURN_CODE: " + str(result.returncode) + "\n\nSTDOUT:\n")
                stream.write(result.stdout or "")
                stream.write("\nSTDERR:\n")
                stream.write(result.stderr or "")
            valid_outputs = all(path is None or path.exists() for path in outputs)
            state_valid = expected_json is None or (
                expected_states is not None and _state(expected_json, expected_states)
            )
            passed = result.returncode == 0 and valid_outputs and state_valid
            record = {"stage": name, "state": "PASS" if passed else "FAIL",
                      "return_code": result.returncode,
                      "elapsed_seconds": round(time.perf_counter() - started, 3),
                      "log": str(log_path), "outputs": [str(path) for path in outputs if path]}
            if not passed:
                record["reason"] = "command failed or an expected artifact/state is missing"
                record["stdout_tail"] = (result.stdout or "")[-1000:]
                record["stderr_tail"] = (result.stderr or "")[-1000:]
            self.records.append(record)
            return passed
        except OSError as exc:
            self.records.append({"stage": name, "state": "FAIL", "reason": str(exc),
                                 "elapsed_seconds": round(time.perf_counter() - started, 3)})
            return False

    def write_summary(self) -> Path:
        target = ROOT / "results/metrics/pipeline_runs" / f"{self.pipeline_id}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise FileExistsError(f"Preserving existing pipeline summary: {target}")
        states = {record["state"] for record in self.records}
        state = "FAIL" if "FAIL" in states else (
            "PARTIAL" if "BLOCKED" in states else "PASS"
        )
        document = {"state": state, "pipeline_id": self.pipeline_id,
                    "created_at_local": dt.datetime.now().astimezone().isoformat(),
                    "project_root": str(ROOT), "stages": self.records,
                    "external_data_transfer_performed": False,
                    "production_project_modified": False}
        with target.open("x", encoding="utf-8") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        return target


def _cmd(*parts: str | Path) -> list[str]:
    return [sys.executable, *map(str, parts)]


def _valid_comparison(path: Path, split: str) -> bool:
    if not _state(path, "EVALUATED"):
        return False
    value = json.loads(path.read_text(encoding="utf-8"))
    return value.get("target_split") == split and value.get("threshold_calibrated_on") == "validation only"


def main() -> int:
    parser = argparse.ArgumentParser(description="Resume-safe PBL4 ArcFace research pipeline")
    parser.add_argument("--mode", required=True,
                        choices=("audit", "baseline", "cpu-pilot", "gpu-preflight",
                                 "evaluate", "export", "report", "all-local"))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--identities", type=int, default=5)
    parser.add_argument("--images-per-identity", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    args = parser.parse_args()
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_id = args.run_id or _discover_pilot() or f"cpu_pilot_{stamp}"
    if not run_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for ch in run_id):
        parser.error("run-id may contain only letters, digits, underscore and hyphen")
    pipeline_id = f"{args.mode}_{stamp}_{os.getpid()}"
    pipeline = Pipeline(pipeline_id)
    py = sys.executable

    if args.mode == "gpu-preflight":
        output = ROOT / f"results/metrics/gpu_preflight_{pipeline_id}.json"
        ok = pipeline.stage("environment", _cmd("scripts/check_environment.py", "--output", output),
                           output, ("GPU_READY", "CUDA_UNAVAILABLE"), outputs=[output])
        environment = environment_report(ROOT)
        cuda_available = environment.get("cuda", {}).get("available", False)
        if not cuda_available:
            pipeline.records.append({"stage": "cuda_training", "state": "BLOCKED",
                                     "reason": "No CUDA device is available in this Python environment."})
        summary = pipeline.write_summary()
        print(json.dumps({"state": "BLOCKED" if not cuda_available else "PASS",
                          "summary": str(summary), "cuda_available": cuda_available}, indent=2))
        return 0 if ok else 1

    config_path = (args.config.resolve() if args.config else None)
    if config_path is None:
        preferred = ROOT / "configs" / f"{run_id}_evaluation.yaml"
        config_path = preferred if preferred.is_file() else ROOT / "configs/evaluation.yaml"
    if not config_path.is_file() and args.mode in {"evaluate", "export", "all-local"}:
        pipeline.records.append({"stage": "configuration", "state": "BLOCKED",
                                 "reason": f"Evaluation config not found: {config_path}"})
        summary = pipeline.write_summary()
        print(json.dumps({"state": "BLOCKED", "summary": str(summary)}, indent=2))
        return 0
    eval_config = load_yaml(config_path) if config_path.is_file() else {}
    split_root = _rooted(eval_config.get("split_root", "dataset/digiface/splits"))
    checkpoint = _rooted(eval_config.get("finetuned_checkpoint",
                              f"checkpoints/cpu_pilot/{run_id}/best.pt"))
    original_onnx = _rooted(eval_config.get("original_onnx", "models/original/buffalo_l/w600k_r50.onnx"))
    finetuned_onnx = _rooted(eval_config.get("finetuned_onnx",
                                f"models/finetuned/cpu_pilot/{run_id}/iresnet50_arcface_cpu_pilot.onnx"))
    train_config_path = _rooted(eval_config.get("train_config", f"configs/{run_id}_train.yaml"))
    result_dir = _rooted(eval_config.get("results_dir", f"results/comparisons/cpu_pilot/{run_id}"))
    chart_dir = _rooted(eval_config.get("chart_dir", f"results/charts/cpu_pilot/{run_id}/comparison"))
    export_report = _rooted(eval_config.get("export_report", f"reports/cpu_pilot_onnx_export_{run_id}.json"))
    lock_path = _rooted(eval_config.get("test_lock", f"results/metrics/cpu_pilot/{run_id}/test_selection.lock.json"))
    expected_validation = result_dir / f"validation_{run_id}_validation_comparison.json"
    expected_test = result_dir / f"test_{run_id}_test_once_comparison.json"

    if args.mode in {"audit", "all-local"}:
        env_path = ROOT / f"results/metrics/environment_{pipeline_id}.json"
        env_ok = pipeline.stage("environment", _cmd("scripts/check_environment.py", "--output", env_path),
                                env_path, ("GPU_READY", "CUDA_UNAVAILABLE"), outputs=[env_path])
        data_path = ROOT / f"results/metrics/digiface_integrity_{pipeline_id}.json"
        data_ok = pipeline.stage("dataset_audit", _cmd("scripts/audit_digiface_integrity.py", "--output", data_path),
                                 data_path, "PASS", outputs=[data_path])
        weight_path = ROOT / f"results/metrics/buffalo_weight_reverification_{pipeline_id}.json"
        weight_ok = pipeline.stage("buffalo_weight_verification", _cmd("scripts/verify_weights.py", "--output", weight_path),
                                   weight_path, "VERIFIED", outputs=[weight_path])
        if args.mode == "all-local":
            existing_xml = sorted((ROOT / "results/metrics/pipeline_runs").glob("*_pytest.xml"),
                                  key=lambda path: path.stat().st_mtime)
            source_fingerprint = _test_source_fingerprint()
            tests_ok = False
            if existing_xml:
                sidecar = existing_xml[-1].with_suffix(".source.json")
                try:
                    root = ET.parse(existing_xml[-1]).getroot()
                    sidecar_data = json.loads(sidecar.read_text(encoding="utf-8"))
                    tests_ok = (int(root.attrib.get("failures", 0)) == 0 and
                                int(root.attrib.get("errors", 0)) == 0 and
                                int(root.attrib.get("tests", 0)) > 0 and
                                sidecar_data.get("source_fingerprint") == source_fingerprint)
                except (OSError, ET.ParseError, ValueError, json.JSONDecodeError):
                    tests_ok = False
            if tests_ok:
                pipeline.records.append({"stage": "full_pytest", "state": "SKIPPED",
                                         "reason": "latest passing JUnit report matches current source fingerprint",
                                         "report": str(existing_xml[-1])})
            else:
                junit_path = ROOT / f"results/metrics/pipeline_runs/{pipeline_id}_pytest.xml"
                junit_path.parent.mkdir(parents=True, exist_ok=True)
                tests_ok = pipeline.stage("full_pytest", _cmd("-m", "pytest", "tests", "-q", "--junitxml", junit_path),
                                          outputs=[junit_path])
                if tests_ok:
                    root = ET.parse(junit_path).getroot()
                    tests_ok = (int(root.attrib.get("failures", 0)) == 0 and
                                int(root.attrib.get("errors", 0)) == 0 and
                                int(root.attrib.get("tests", 0)) > 0)
                    sidecar = junit_path.with_suffix(".source.json")
                    with sidecar.open("x", encoding="utf-8") as stream:
                        json.dump({"source_fingerprint":source_fingerprint,
                                   "test_count":int(root.attrib.get("tests",0)),
                                   "failures":int(root.attrib.get("failures",0)),
                                   "errors":int(root.attrib.get("errors",0))},stream,indent=2)
                        stream.write("\n")
        else:
            tests_ok = True
        if args.mode == "audit":
            summary = pipeline.write_summary()
            print(json.dumps({"state": "PASS" if env_ok and data_ok and weight_ok else "PARTIAL",
                              "summary": str(summary)}, indent=2))
            return 0
    else:
        env_ok = data_ok = weight_ok = True
        tests_ok = True

    if args.mode in {"baseline", "all-local"}:
        baseline_path = ROOT / "results/metrics/buffalo_baseline_validation.json"
        baseline_ok = pipeline.stage(
            "baseline_validation",
            _cmd("scripts/evaluate_baseline.py", "--output-dir", "results/metrics",
                 "--run-id", "buffalo_baseline_validation"),
            baseline_path, "BASELINE_VALIDATION_COMPLETED", outputs=[baseline_path,
              ROOT / "results/metrics/buffalo_baseline_validation.csv"],
            prerequisites=data_ok and weight_ok)
    else:
        baseline_ok = True

    if args.mode in {"cpu-pilot", "all-local"}:
        if _pilot_complete(run_id):
            pipeline.records.append({"stage": "cpu_pilot", "state": "SKIPPED",
                                     "reason": "verified pilot checkpoint and training summary already exist",
                                     "checkpoint": str(ROOT / "checkpoints/cpu_pilot" / run_id / "best.pt")})
            pilot_ok = True
        else:
            environment = environment_report(ROOT)
            available = environment.get("hardware", {}).get("ram", {}).get("available_bytes") or 0
            if available < 2 * 1024**3:
                pipeline.records.append({"stage": "cpu_pilot", "state": "BLOCKED",
                                         "reason": f"Only {available/1024**3:.2f} GiB RAM is available; pilot minimum guard is 2 GiB."})
                pilot_ok = False
            else:
                prepare = pipeline.stage("cpu_pilot_prepare", _cmd(
                    "scripts/prepare_cpu_pilot.py", "--run-id", run_id,
                    "--identities", str(args.identities), "--images-per-identity", str(args.images_per_identity),
                    "--batch-size", str(args.batch_size), "--epochs", str(args.epochs),
                    "--learning-rate", str(args.learning_rate)), outputs=[ROOT / "configs" / f"{run_id}_train.yaml",
                    ROOT / "configs" / f"{run_id}_evaluation.yaml"])
                pilot_ok = False
                if prepare:
                    pilot_ok = pipeline.stage("cpu_pilot_train", _cmd("scripts/train.py", "--config",
                        ROOT / "configs" / f"{run_id}_train.yaml"), prerequisites=prepare)
                    pilot_ok = pilot_ok and _pilot_complete(run_id)
    else:
        pilot_ok = _pilot_complete(run_id)

    if args.mode in {"evaluate", "all-local"}:
        if args.mode == "evaluate":
            split = args.split
            output = result_dir / f"{split}_{run_id}_manual_comparison.json"
            command = _cmd("scripts/evaluate.py", "--config", config_path,
                           "--split", split, "--run-id", run_id + "_manual")
        else:
            split = "validation"
            output = expected_validation
            command = _cmd("scripts/evaluate.py", "--config", config_path,
                           "--split", "validation", "--run-id", run_id + "_validation")
        exists_valid = _valid_comparison(output, split)
        if exists_valid:
            pipeline.records.append({"stage": f"evaluate_{split}", "state": "SKIPPED",
                                     "reason": "valid result already exists; preserved", "output": str(output)})
            validation_ok = True if split == "validation" else _valid_comparison(expected_validation, "validation")
        elif output.exists():
            pipeline.records.append({"stage": f"evaluate_{split}", "state": "BLOCKED",
                                     "reason": "existing result is invalid; preserving and refusing a second run",
                                     "output": str(output)})
            validation_ok = False
        else:
            validation_ok = pipeline.stage(f"evaluate_{split}", command, output,
                                           prerequisites=pilot_ok and data_ok and weight_ok and tests_ok,
                                           outputs=[output])
    else:
        validation_ok = _valid_comparison(expected_validation, "validation")

    if args.mode in {"export", "all-local"}:
        if export_report.exists() and _state(export_report, "ONNX_EXPORT_VERIFIED"):
            export_value = json.loads(export_report.read_text(encoding="utf-8"))
            export_ok = finetuned_onnx.is_file() and export_value.get("output_sha256") == sha256_file(finetuned_onnx)
            pipeline.records.append({"stage": "onnx_export", "state": "SKIPPED" if export_ok else "BLOCKED",
                                     "reason": "verified export and matching model exist; preserved" if export_ok else "export report/model hash mismatch; preserved",
                                     "output": str(export_report)})
        elif export_report.exists():
            export_ok = False
            pipeline.records.append({"stage": "onnx_export", "state": "BLOCKED",
                                     "reason": "existing export report is invalid; preserving", "output": str(export_report)})
        else:
            export_ok = pipeline.stage("onnx_export", _cmd(
                "scripts/export_onnx.py", "--checkpoint", checkpoint,
                "--output", finetuned_onnx, "--report", export_report,
                "--device", eval_config.get("device", "cpu")), export_report,
                "ONNX_EXPORT_VERIFIED", prerequisites=pilot_ok,
                outputs=[finetuned_onnx, export_report])
    else:
        export_ok = _state(export_report, "ONNX_EXPORT_VERIFIED")

    if args.mode == "all-local":
        if lock_path.exists():
            frozen = {"train_manifest":split_root/"train.jsonl", "validation_manifest":split_root/"validation.jsonl",
                      "test_manifest":split_root/"test.jsonl", "labels":split_root/"labels.json",
                      "split_summary":split_root/"split_summary.json"}
            try:
                verify_test_lock(lock_path, train_config_path, config_path, checkpoint,
                                 original_onnx, finetuned_onnx, frozen_files=frozen)
                lock_valid = True
                lock_reason = "frozen hashes verified; existing lock preserved"
            except (OSError, ValueError, PermissionError) as exc:
                lock_valid = False
                lock_reason = f"lock verification failed: {exc}"
            pipeline.records.append({"stage": "selection_lock", "state": "SKIPPED" if lock_valid else "BLOCKED",
                                     "reason": lock_reason, "output": str(lock_path)})
        else:
            lock_valid = False
            if validation_ok and export_ok and checkpoint.is_file():
                lock_command = _cmd("scripts/freeze_selection.py", "--train-config", train_config_path,
                    "--evaluation-config", config_path, "--checkpoint", checkpoint,
                    "--lock", lock_path, "--export-report", export_report)
                lock_valid = pipeline.stage("selection_lock", lock_command, lock_path,
                                            "FROZEN_FOR_FINAL_TEST", outputs=[lock_path])
            else:
                pipeline.records.append({"stage": "selection_lock", "state": "BLOCKED",
                                         "reason": "validation choice or ONNX parity is not verified"})
        if expected_test.exists():
            test_ok = lock_valid and _valid_comparison(expected_test, "test")
            pipeline.records.append({"stage": "test_evaluation", "state": "SKIPPED" if test_ok else "BLOCKED",
                                     "reason": "existing exploratory test result preserved; it will not be rerun" if test_ok else "test output exists but lock/result validation failed; preserving",
                                     "output": str(expected_test)})
        elif lock_valid:
            test_ok = pipeline.stage("test_evaluation", _cmd("scripts/evaluate.py", "--config", config_path,
                "--split", "test", "--run-id", run_id + "_test_once"), expected_test,
                "EVALUATED", prerequisites=True, outputs=[expected_test])
        else:
            test_ok = False
            pipeline.records.append({"stage": "test_evaluation", "state": "BLOCKED",
                                     "reason": "test remains locked until selection freeze succeeds"})

        # Produce versioned local bundles. This creates archives only; it does not transfer data.
        code_bundle = ROOT / f"results/colab_bundles/pbl4_arcface_code_{pipeline_id}.zip"
        data_bundle = ROOT / f"results/colab_bundles/digiface_aligned_dataset_{pipeline_id}.zip"
        package_command = _cmd("scripts/package_colab_bundle.py", "--output-code", code_bundle,
                               "--include-dataset", "--output-dataset", data_bundle)
        package_ok = pipeline.stage("colab_bundles", package_command,
                                    outputs=[code_bundle, data_bundle])
        report_ok = pipeline.stage("reports", _cmd("scripts/generate_report.py", "--run-id", run_id),
                                   prerequisites=True)
        try:
            from src.utils.environment import environment_report as _environment_report
            env_now = _environment_report(ROOT)
            cuda_available = env_now.get("cuda", {}).get("available", False)
        except Exception as exc:
            cuda_available = False
            pipeline.records.append({"stage": "gpu_inventory", "state": "FAIL", "reason": str(exc)})
        if not cuda_available:
            pipeline.records.append({"stage": "gpu_full_training", "state": "BLOCKED",
                                     "reason": "No NVIDIA CUDA device is available; Colab bundle is prepared but not transferred."})
    elif args.mode == "report":
        report_ok = pipeline.stage("reports", _cmd("scripts/generate_report.py", "--run-id", run_id))
    else:
        report_ok = True

    summary = pipeline.write_summary()
    final_state = "FAIL" if any(r["state"] == "FAIL" for r in pipeline.records) else (
        "PARTIAL" if any(r["state"] == "BLOCKED" for r in pipeline.records) else "PASS")
    print(json.dumps({"state": final_state, "run_id": run_id, "summary": str(summary),
                      "stages": pipeline.records}, ensure_ascii=False, indent=2))
    return 1 if final_state == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
