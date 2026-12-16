import unittest

from src.training.train import validate_resume_best_payload


class ResumeBestCheckpointTests(unittest.TestCase):
    def _pair(self):
        latest = {
            "state": "FINE_TUNING_CHECKPOINT", "epoch": 6, "best_epoch": 4,
            "source_onnx_sha256": "a" * 64, "identity_to_index": {"id1": 0, "id2": 1},
            "training_data_manifest_sha256": "b" * 64,
        }
        best = {
            "state": "FINE_TUNING_CHECKPOINT", "epoch": 4, "best_epoch": 4,
            "source_onnx_sha256": "a" * 64, "identity_to_index": {"id1": 0, "id2": 1},
            "training_data_manifest_sha256": "b" * 64, "validation_metrics": {"macro_f1": 0.5},
        }
        return latest, best

    def test_accepts_matching_validation_selected_checkpoint(self):
        latest, best = self._pair()
        validate_resume_best_payload(latest, best, "a" * 64, {"id1": 0, "id2": 1}, "b" * 64)

    def test_rejects_wrong_best_epoch(self):
        latest, best = self._pair()
        best["epoch"] = 3
        with self.assertRaisesRegex(ValueError, "best_epoch"):
            validate_resume_best_payload(latest, best, "a" * 64, {"id1": 0, "id2": 1}, "b" * 64)

    def test_rejects_changed_training_manifest(self):
        latest, best = self._pair()
        best["training_data_manifest_sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "different train data"):
            validate_resume_best_payload(latest, best, "a" * 64, {"id1": 0, "id2": 1}, "b" * 64)


if __name__ == "__main__":
    unittest.main()
