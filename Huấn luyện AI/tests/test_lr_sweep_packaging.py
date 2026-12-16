from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.run_lr_sweep import _package_results, _persist_candidate_artifacts


class SweepPackagingTests(unittest.TestCase):
    def test_candidate_export_report_is_persisted_and_packaged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            onnx = source / "candidate.onnx"
            export_report = source / "candidate_export.json"
            checkpoint = source / "candidate_best.pt"
            onnx.write_bytes(b"onnx model fixture")
            export_report.write_text(json.dumps({"state": "ONNX_EXPORT_VERIFIED"}), encoding="utf-8")
            checkpoint.write_bytes(b"pytorch checkpoint fixture")

            output = root / "output"
            persisted_onnx, persisted_report, persisted_checkpoint = _persist_candidate_artifacts(
                output, "candidate", onnx, export_report, checkpoint)
            self.assertTrue(persisted_onnx.is_file())
            self.assertTrue(persisted_report.is_file())
            self.assertTrue(persisted_checkpoint.is_file())

            summary = {
                "run_id": "regression",
                "training": {
                    "candidate": {
                        "training": {"checkpoint_best": str(checkpoint)}
                    }
                },
            }
            result = _package_results(output, summary)
            self.assertEqual(result["state"], "PACKAGE_VERIFIED")
            with zipfile.ZipFile(result["path"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("models/candidate_export.json", archive.namelist())
                manifest = json.loads(archive.read("RESULTS_MANIFEST.json"))
            self.assertFalse(manifest["contains_raw_dataset"])
            self.assertFalse(manifest["test_used_for_selection"])

    def test_existing_conflicting_artifact_is_preserved_and_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            onnx = source / "candidate.onnx"
            export_report = source / "candidate_export.json"
            checkpoint = source / "candidate_best.pt"
            onnx.write_bytes(b"verified source model")
            export_report.write_text("{}", encoding="utf-8")
            checkpoint.write_bytes(b"verified source checkpoint")

            output = root / "output"
            conflicting = output / "models" / "candidate_export.json"
            conflicting.parent.mkdir(parents=True)
            conflicting.write_text("different existing report", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                _persist_candidate_artifacts(output, "candidate", onnx, export_report, checkpoint)
            self.assertEqual(conflicting.read_text(encoding="utf-8"), "different existing report")


if __name__ == "__main__":
    unittest.main()
