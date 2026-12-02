import os
from pathlib import Path
import unittest
from unittest.mock import patch

import ai_service


class RecognitionThresholdConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.profile = ai_service.face_engine.MODEL_PROFILE
        self.reference = ai_service._recognition_profile_config()[3]

    def test_launcher_threshold_must_match_model_profile(self):
        with patch.dict(os.environ, {"FACE_RECOGNITION_THRESHOLD": repr(self.reference)}):
            self.assertEqual(ai_service._recognition_threshold(), self.reference)

    def test_missing_launcher_threshold_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "FACE_RECOGNITION_THRESHOLD is missing"):
                ai_service._recognition_threshold()

    def test_mismatched_threshold_is_rejected(self):
        wrong = 0.45 if abs(self.reference - 0.45) > 1e-6 else 0.44
        with patch.dict(os.environ, {"FACE_RECOGNITION_THRESHOLD": str(wrong)}):
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                ai_service._recognition_threshold()

    def test_profile_is_preview_only_and_cannot_enable_attendance(self):
        with patch.dict(os.environ, {"FACE_RECOGNITION_THRESHOLD": repr(self.reference)}):
            runtime = ai_service.AIRuntime()
            runtime.engine._initialized = True
            status = runtime.health()
            self.assertTrue(status["threshold_configuration_valid"])
            self.assertEqual(status["threshold"], self.reference)
            self.assertEqual(status["threshold_status"], "PREVIEW_ONLY")
            self.assertFalse(status["attendance_ready"])
            self.assertEqual(status["operating_mode"], "PREVIEW_ONLY")

    def test_launcher_exports_profile_threshold_and_checks_preview_guard(self):
        root = Path(__file__).resolve().parents[1]
        launcher = (root / "scripts" / "start_test_clone.ps1").read_text(encoding="utf-8")
        profile = ai_service._recognition_profile_config()[2]
        self.assertEqual(profile["threshold_status"], "PREVIEW_ONLY")
        self.assertIn("$profile.PSObject.Properties['threshold_reference']", launcher)
        self.assertIn("FACE_RECOGNITION_THRESHOLD=$threshold.ToString('R'", launcher)
        self.assertIn("$aiHealth.operating_mode -ne 'PREVIEW_ONLY'", launcher)


if __name__ == "__main__":
    unittest.main()
