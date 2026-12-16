from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ArcFaceSweepNotebookTests(unittest.TestCase):
    def test_notebook_is_valid_and_all_code_cells_compile(self):
        path = ROOT / "notebooks/digiface_arcface_lr_sweep_colab.ipynb"
        notebook = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        self.assertGreaterEqual(len(notebook["cells"]), 6)
        for index, cell in enumerate(notebook["cells"]):
            if cell.get("cell_type") == "code":
                compile("".join(cell.get("source", [])), f"{path}#cell-{index}", "exec")

    def test_notebook_has_cloud_gate_checksums_and_real_sweep_commands(self):
        path = ROOT / "notebooks/digiface_arcface_lr_sweep_colab.ipynb"
        notebook_text = path.read_text(encoding="utf-8")
        self.assertIn("drive.mount", notebook_text)
        self.assertIn("I_ACCEPT_DIGIFACE_CLOUD_PROCESSING", notebook_text)
        self.assertIn("CODE_BUNDLE_MANIFEST.json", notebook_text)
        self.assertIn("DIGIFACE_DATA_BUNDLE_MANIFEST.json", notebook_text)
        self.assertIn("scripts/run_lr_sweep.py", notebook_text)
        self.assertIn("CODE_SHA256 = sha256_file(CODE_ZIP)", notebook_text)
        self.assertNotIn("PENDING_CODE_BUNDLE_SHA256", notebook_text)

    def test_sweep_runner_never_loads_test_manifest(self):
        source = (ROOT / "scripts/run_lr_sweep.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"read_jsonl\([^\n]*test\.jsonl")
        self.assertIn('"test_manifest_opened": False', source)


if __name__ == "__main__":
    unittest.main()
