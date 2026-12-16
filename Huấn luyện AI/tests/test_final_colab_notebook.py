from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "notebooks/digiface_arcface_final_colab.ipynb"


def _cells():
    return json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]


def test_final_colab_notebook_and_every_code_cell_compile() -> None:
    cells = _cells()
    assert len(cells) == 8
    code = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "code"]
    assert len(code) == 4
    for index, source in enumerate(code):
        compile(source, f"final-colab-cell-{index}", "exec")


def test_bootstrap_verifies_hashes_extracts_safely_and_is_resume_stable() -> None:
    source = "".join(_cells()[1]["source"])
    assert "HANDOFF_PATH" not in source  # single explicit handoff path is named HANDOFF
    assert "HANDOFF=INPUT/" in source
    assert 'digest(archive)!=item["sha256"]' in source
    assert 'safe_extract(INPUT/EXPECTED["code"]["filename"],PROJECT)' in source
    assert "verify_colab_bundles.py" in source and "--verify-extracted" in source
    assert "PBL4_ArcFace_Training_{RUN_ID}" in source
    assert "digiface_cloud_processing_authorization_20261128.json" in source
    assert '"authorization" in CLOUD.get("record_type"' in source


def test_final_runner_does_not_evaluate_test_and_uses_only_two_models() -> None:
    source = (ROOT / "scripts/run_final_experiment.py").read_text(encoding="utf-8")
    notebook_run_cell = "".join(_cells()[5]["source"])
    assert '--split","validation' in source
    assert '--split","test' not in source
    assert "verify_dataset" in source and "test_rows_prepared_not_evaluated" in source
    assert "MODEL_SELECTION_FROZEN" in (ROOT / "scripts/select_final_model.py").read_text(encoding="utf-8")
    assert "run_final_experiment.py" in notebook_run_cell


def test_final_configuration_matches_config_a_with_fixed_seed() -> None:
    import yaml
    config = yaml.safe_load((ROOT / "configs/final/final_train_20261128_seed42.yaml").read_text(encoding="utf-8"))
    assert config["seed"] == 42
    assert config["train_from"] == "layer4" and config["freeze_mode"] == "partial"
    assert config["backbone_learning_rate"] == 1e-5
    assert config["arcface_head_learning_rate"] == 1e-4
    assert config["model_selection_policy"] == "far_first"
