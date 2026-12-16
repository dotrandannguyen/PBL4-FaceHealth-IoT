import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluation.metrics import calibrate_from_open_set, calibrate_threshold, evaluate_open_set
from src.evaluation.test_lock import freeze_selection, verify_test_lock


class MetricTests(unittest.TestCase):
    def test_max_cosine_open_set_metrics_use_known_and_unknown_denominators(self):
        a = np.zeros(512, dtype=np.float32); a[0] = 1
        b = np.zeros(512, dtype=np.float32); b[1] = 1
        unknown = np.zeros(512, dtype=np.float32); unknown[2] = 1
        rows = [
            {"path": "a_gallery.jpg", "identity": "person_a", "role": "gallery"},
            {"path": "b_gallery.jpg", "identity": "person_b", "role": "gallery"},
            {"path": "a_probe.jpg", "identity": "person_a", "role": "probe"},
            {"path": "unknown_probe.jpg", "identity": "person_c", "role": "unknown_probe"},
        ]
        vectors = {"a_gallery.jpg": a, "b_gallery.jpg": b,
                   "a_probe.jpg": a, "unknown_probe.jpg": unknown}
        result = evaluate_open_set(rows, vectors, threshold=0.7)
        self.assertEqual(result["known_identification_accuracy"], 1.0)
        self.assertEqual(result["unknown_false_accept_rate"], 0.0)
        self.assertEqual(result["known_false_reject_rate"], 0.0)
        self.assertEqual(result["no_decision_count"], 0)
        self.assertEqual(result["open_set_identification_accuracy"], 1.0)
        self.assertEqual(result["unknown_correct_rejection_count"], 1)

    def test_no_decision_is_not_double_counted_as_known_false_reject(self):
        a = np.zeros(512, dtype=np.float32); a[0] = 1
        rows = [
            {"path": "known_gallery.jpg", "identity": "person_a", "role": "gallery"},
            {"path": "known_missing.jpg", "identity": "person_a", "role": "probe"},
            {"path": "unknown_missing.jpg", "identity": "person_b", "role": "unknown_probe"},
        ]
        result = evaluate_open_set(rows, {"known_gallery.jpg": a}, threshold=0.7)
        self.assertEqual(result["no_decision_count"], 2)
        self.assertEqual(result["known_false_reject_count"], 0)
        self.assertEqual(result["known_false_reject_rate"], 0.0)
        self.assertEqual(result["known_probe_count"], 1)
        self.assertEqual(result["unknown_probe_count"], 1)
        self.assertEqual(result["unknown_false_accept_rate"], 0.0)
        self.assertEqual(result["open_set_identification_accuracy"], 0.0)
        self.assertEqual(result["unknown_correct_rejection_count"], 0)

    def test_calibration_uses_only_supplied_validation_scores(self):
        result = calibrate_threshold([0.8, 0.9], [0.2, 0.85], target_far=0.5)
        self.assertLessEqual(result["far"], 0.5)
        self.assertEqual(result["genuine_count"], 2)
        self.assertEqual(result["impostor_count"], 2)
    def test_open_set_calibration_uses_unknown_probe_max_scores(self):
        angle = np.deg2rad(36.0)
        gallery_a = np.zeros(512, dtype=np.float32); gallery_a[0] = 1.0
        gallery_b = np.zeros(512, dtype=np.float32)
        gallery_b[0] = np.cos(angle); gallery_b[1] = np.sin(angle)
        probe_a = np.zeros(512, dtype=np.float32)
        probe_a[0] = np.cos(np.deg2rad(20.0)); probe_a[1] = np.sin(np.deg2rad(20.0))
        probe_b = np.zeros(512, dtype=np.float32)
        probe_b[0] = np.cos(np.deg2rad(16.0)); probe_b[1] = np.sin(np.deg2rad(16.0))
        unknown = np.zeros(512, dtype=np.float32); unknown[2] = 1.0
        rows = [
            {"path":"a.jpg","identity":"a","role":"gallery"},
            {"path":"b.jpg","identity":"b","role":"gallery"},
            {"path":"a_probe.jpg","identity":"a","role":"probe"},
            {"path":"b_probe.jpg","identity":"b","role":"probe"},
            {"path":"unknown.jpg","identity":"u","role":"unknown_probe"},
            {"path":"unknown_missing.jpg","identity":"u","role":"unknown_probe"},
        ]
        vectors = {"a.jpg":gallery_a,"b.jpg":gallery_b,"a_probe.jpg":probe_a,
                   "b_probe.jpg":probe_b,"unknown.jpg":unknown}
        result = calibrate_from_open_set(rows, vectors, target_far=0.01)
        self.assertAlmostEqual(result["threshold"], float(np.cos(np.deg2rad(20.0))), places=5)
        self.assertEqual(result["far"], 0.0)
        self.assertEqual(result["far_denominator"], 2)
        self.assertEqual(result["unknown_probe_scores_available"], 1)
        self.assertEqual(result["unknown_probe_no_decision_count"], 1)
        self.assertIn("MAX Cosine", result["calibration_population"])

    def test_calibration_far_denominator_cannot_exclude_valid_unknown_scores(self):
        with self.assertRaises(ValueError):
            calibrate_threshold([0.8], [0.2, 0.3], target_far=0.1, far_denominator=1)



class TestLockTests(unittest.TestCase):
    def test_test_set_requires_frozen_and_unchanged_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = {}
            for name in ("train.yaml", "evaluation.yaml", "best.pt", "original.onnx", "finetuned.onnx"):
                path = root / name
                path.write_text(name, encoding="utf-8")
                files[name] = path
            lock = root / "test_selection.lock.json"
            record = freeze_selection(lock, files["train.yaml"], files["evaluation.yaml"],
                                      files["best.pt"], files["original.onnx"],
                                      {"macro_f1": None}, files["finetuned.onnx"])
            self.assertEqual(record["state"], "FROZEN_FOR_FINAL_TEST")
            verify_test_lock(lock, files["train.yaml"], files["evaluation.yaml"],
                             files["best.pt"], files["original.onnx"],
                             files["finetuned.onnx"])
            files["evaluation.yaml"].write_text("changed", encoding="utf-8")
            with self.assertRaises(PermissionError):
                verify_test_lock(lock, files["train.yaml"], files["evaluation.yaml"],
                                 files["best.pt"], files["original.onnx"],
                                 files["finetuned.onnx"])


if __name__ == "__main__":
    unittest.main()
