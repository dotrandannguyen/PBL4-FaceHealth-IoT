"""Deterministic tests for the AI1 guided-capture quality and stability gates."""

import unittest

import cv2
import numpy as np

import face_engine
from ai1_standalone_core.pose_tracking import GuidedPoseTracker


def valid_frontal_outcome(sharpness=25.0):
    face = {
        "bbox": np.asarray([200.0, 100.0, 440.0, 400.0]),
        "keypoints": np.asarray([
            [265.0, 200.0], [375.0, 200.0], [320.0, 260.0],
            [280.0, 320.0], [360.0, 320.0],
        ]),
        "head_pose": {
            "rotation_matrix": np.eye(3),
            "reprojection_error_px": 2.0,
            "positive_depth": True,
            "raw_yaw": 0.0,
            "raw_pitch": 179.0,
        },
    }
    return {
        "status": "OK",
        "face_count": 1,
        "face": face,
        "quality": {"ready": True, "sharpness": sharpness},
    }


class PoseEvaluatorTests(unittest.TestCase):
    def test_legacy_pose_labels_and_landmark_estimate_are_finite(self):
        self.assertEqual(face_engine.classify_head_pose(0, 0), "frontal")
        self.assertEqual(face_engine.classify_head_pose(22, 0), "left")
        self.assertEqual(face_engine.classify_head_pose(-22, 0), "right")
        self.assertEqual(face_engine.classify_head_pose(0, 20), "up")
        self.assertEqual(face_engine.classify_head_pose(0, -20), "down")
        keypoints = np.asarray([
            [270.0, 190.0], [370.0, 190.0], [320.0, 250.0],
            [285.0, 320.0], [355.0, 320.0],
        ])
        pose = face_engine.estimate_head_pose(keypoints, (480, 640, 3))
        self.assertTrue(np.isfinite(pose["yaw"]))
        self.assertTrue(np.isfinite(pose["pitch"]))

    def test_quality_gate_rejects_weak_detection_small_face_and_dark_frame(self):
        rng = np.random.default_rng(11)
        frame = rng.integers(55, 190, size=(480, 640, 3), dtype=np.uint8)
        face = {"bbox": [230, 135, 410, 355], "detection_score": 0.9}
        self.assertTrue(face_engine.assess_capture_quality(frame, face)["ready"])
        self.assertFalse(face_engine.assess_capture_quality(
            frame, {**face, "detection_score": 0.4}
        )["ready"])
        self.assertFalse(face_engine.assess_capture_quality(
            frame, {**face, "bbox": [310, 230, 330, 250]}
        )["ready"])
        self.assertFalse(face_engine.assess_capture_quality(np.zeros_like(frame), face)["ready"])


class GuidedCaptureTests(unittest.TestCase):
    def tracker(self):
        return GuidedPoseTracker(
            stable_frames=2,
            stability_window_seconds=3.0,
            max_interframe_gap_seconds=3.0,
            pose_timeout_seconds=30.0,
            stale_seconds=0.75,
        )

    def observe(self, tracker, sequence, captured_at, now, outcome=None, sharpness=25.0):
        return tracker.observe(
            "frontal",
            outcome if outcome is not None else valid_frontal_outcome(sharpness),
            np.full((480, 640, 3), sequence, dtype=np.uint8),
            sequence,
            captured_at,
            now=now,
            received_at=captured_at + 0.05,
        )

    def test_auto_capture_requires_unique_fresh_stable_frames_and_selects_sharpest(self):
        tracker = self.tracker()
        first = self.observe(tracker, 1, 1.0, 1.1, sharpness=20)
        self.assertEqual(first["status"], "STABILIZING")

        repeated = self.observe(tracker, 1, 1.2, 1.3, sharpness=200)
        self.assertEqual(repeated["status"], "STALE_FRAME")
        self.assertEqual(repeated["stable_count"], 1)

        second = self.observe(tracker, 2, 1.6, 1.7, sharpness=80)
        self.assertEqual(second["status"], "CAPTURE_READY")
        self.assertEqual(second["stable_count"], 2)
        self.assertAlmostEqual(second["candidate"]["sharpness"], 80)
        self.assertTrue(tracker.candidate_is_fresh(second["candidate"]))

    def test_multiple_faces_invalidate_stability_and_old_frames_are_not_counted(self):
        tracker = self.tracker()
        self.observe(tracker, 1, 1.0, 1.1)
        multi = valid_frontal_outcome()
        multi["faces"] = [{}, {}]
        result = self.observe(tracker, 2, 1.5, 1.6, outcome=multi)
        self.assertEqual(result["status"], "QUALITY_REJECTED")
        self.assertEqual(result["rejected_code"], "MULTIPLE FACES")
        self.assertEqual(result["stable_count"], 0)

        stale = self.observe(tracker, 3, 1.0, 1.7)
        self.assertEqual(stale["status"], "STALE_FRAME")
        self.assertEqual(stale["stable_count"], 0)


if __name__ == "__main__":
    unittest.main()
