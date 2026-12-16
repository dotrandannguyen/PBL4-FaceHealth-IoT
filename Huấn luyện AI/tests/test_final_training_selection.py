from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from src.training.train import validation_selection_key


def _metrics(known: float, far: float, frr: float, f1: float) -> dict:
    return {
        "known_identification_accuracy": known,
        "unknown_false_accept_rate": far,
        "known_false_reject_rate": frr,
        "classification_metrics": {"macro_f1": f1},
    }


def test_selection_respects_far_gate_then_prefers_known_accuracy() -> None:
    # Lower FAR is secondary once the target is met; the model must retain
    # useful known-person recognition rather than rejecting everyone.
    accurate = validation_selection_key(_metrics(.94, 0.0, .06, .90), .01, 4)
    reject_all = validation_selection_key(_metrics(.10, 0.0, .90, .08), .01, 2)
    assert accurate > reject_all


def test_selection_prefers_meeting_far_target() -> None:
    within = validation_selection_key(_metrics(.80, 0.0, .20, .70), .01, 3)
    outside = validation_selection_key(_metrics(.99, .02, .01, .95), .01, 2)
    assert within > outside


def test_selection_is_deterministic_and_prefers_earlier_epoch_on_full_tie() -> None:
    metrics = _metrics(.8, 0.0, .2, .7)
    assert validation_selection_key(metrics, .01, 2) > validation_selection_key(metrics, .01, 3)


def test_baseline_cli_passes_final_split_arguments(monkeypatch, capsys) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "evaluate_baseline.py"
    spec = importlib.util.spec_from_file_location("evaluate_baseline_for_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    captured: dict = {}

    def fake_run(output_dir, run_id, target_far, split_root=None, dataset_root=None):
        captured.update(output_dir=output_dir, run_id=run_id, target_far=target_far,
                        split_root=split_root, dataset_root=dataset_root)
        return {"state": "BASELINE_VALIDATION_COMPLETED", "output_files": {},
                "threshold_calibration": {}, "metrics": {}, "processing": {}}

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(sys, "argv", [str(script), "--run-id", "final", "--target-far", "0.02",
                                      "--split-root", "custom/split", "--dataset-root", "custom/images",
                                      "--output-dir", "custom/output"])
    assert module.main() == 0
    assert captured["run_id"] == "final"
    assert captured["target_far"] == 0.02
    assert captured["split_root"] == Path("custom/split")
    assert captured["dataset_root"] == Path("custom/images")
    assert captured["output_dir"] == Path("custom/output")
    assert '"BASELINE_VALIDATION_COMPLETED"' in capsys.readouterr().out


def test_final_model_selection_requires_validation_and_far_gate(tmp_path) -> None:
    import json
    from scripts.select_final_model import select

    comparison = {
        "state": "EVALUATED", "target_split": "validation",
        "threshold_calibrated_on": "validation only", "test_used_for_selection": False,
        "models": {
            "buffalo_original": {"target_metrics": {"open_set_identification_accuracy": .8,
                "known_identification_accuracy": .7, "unknown_false_accept_rate": 0.0,
                "known_false_reject_rate": .2, "classification_metrics": {"macro_f1": .75}},
                "offline_processing_time_per_probe_ms": 10.0},
            "buffalo_finetuned": {"target_metrics": {"open_set_identification_accuracy": .9,
                "known_identification_accuracy": .85, "unknown_false_accept_rate": .02,
                "known_false_reject_rate": .1, "classification_metrics": {"macro_f1": .88}},
                "offline_processing_time_per_probe_ms": 9.0},
        },
    }
    source = tmp_path / "comparison.json"
    output = tmp_path / "selection.json"
    source.write_text(json.dumps(comparison), encoding="utf-8")
    result = select(source, output, .01)
    assert result["selected_model"] == "buffalo_original"
    assert result["test_used_for_selection"] is False


def test_final_model_selection_rejects_test_calibration(tmp_path) -> None:
    import json
    import pytest
    from scripts.select_final_model import select

    source = tmp_path / "comparison.json"
    source.write_text(json.dumps({"state": "EVALUATED", "target_split": "validation",
        "threshold_calibrated_on": "test", "test_used_for_selection": True, "models": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        select(source, tmp_path / "selection.json")
