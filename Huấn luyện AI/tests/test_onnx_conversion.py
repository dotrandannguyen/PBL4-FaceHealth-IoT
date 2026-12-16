"""Integration tests on local pretrained weights; no recognition-quality metrics."""

from pathlib import Path
import sys
import tempfile
import unittest

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WEIGHTS = ROOT / "models/original/buffalo_l/w600k_r50.onnx"


@unittest.skipUnless(WEIGHTS.is_file(), "local Buffalo L ONNX weights are not present")
class OnnxConversionTests(unittest.TestCase):
    def test_mapped_backbone_matches_buffalo_and_has_gradient(self):
        from scripts.verify_weights import TOLERANCE, gradient_update_check
        from src.model.weights import compare_onnx_torch, import_buffalo_l_onnx

        torch.set_num_threads(2)
        model, mapping = import_buffalo_l_onnx(WEIGHTS)
        self.assertEqual(mapping["mapped_initializers"], mapping["onnx_initializers"])
        self.assertEqual(mapping["mapped_convolutions"], 53)
        self.assertEqual(mapping["mapped_prelu"], 25)
        parity = compare_onnx_torch(WEIGHTS, model)
        self.assertLessEqual(parity["max_raw_abs"], TOLERANCE["raw_max_absolute_error"])
        self.assertLessEqual(parity["max_raw_relative_l2"], TOLERANCE["raw_relative_l2_error"])
        self.assertGreaterEqual(parity["min_raw_cosine"], TOLERANCE["raw_cosine_minimum"])
        gradient = gradient_update_check(model)
        self.assertGreater(gradient["selected_parameter_max_absolute_change"], 0)

    def test_onnx_export_from_verified_weights_passes_numerical_check(self):
        from src.model.export import export_finetuned
        from src.model.weights import import_buffalo_l_onnx
        from src.utils.io import sha256_file

        torch.set_num_threads(2)
        model, _ = import_buffalo_l_onnx(WEIGHTS)
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as temporary:
            temp = Path(temporary)
            checkpoint = temp / "technical_only.pt"
            torch.save({"state": "TECHNICAL_TEST_ONLY_NOT_FINE_TUNED",
                        "backbone_state_dict": model.state_dict(),
                        "source_onnx_sha256": sha256_file(WEIGHTS)}, checkpoint)
            result = export_finetuned(checkpoint, temp / "technical_only.onnx",
                                      temp / "export_report.json")
            self.assertEqual(result["state"], "ONNX_EXPORT_VERIFIED")
            self.assertEqual(result["output_shape"], ["batch", 512])
            self.assertFalse(result["training_only_arcface_head_exported"])


if __name__ == "__main__":
    unittest.main()
