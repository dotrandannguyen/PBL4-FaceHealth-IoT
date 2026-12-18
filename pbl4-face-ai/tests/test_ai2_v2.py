import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.ai2_v2_features import (
    AI2V2Extractor,
    BLENDSHAPE_NAMES,
    TRIPLET_FEATURE_NAMES,
    _deglare_crop_if_backlit,
    select_face,
    summarize_triplet_v2,
)
from src.ai2_v2_infer import decide_triplet_v2, extractor_options, predict_triplet_v2


def make_obs(*, p_onnx=0.05, blink=0.05, squint=0.10, jaw=0.02, ear=0.28, pitch=0.0):
    bs = [0.01] * len(BLENDSHAPE_NAMES)
    idx = {name: i for i, name in enumerate(BLENDSHAPE_NAMES)}
    bs[idx["eyeBlinkLeft"]] = blink
    bs[idx["eyeBlinkRight"]] = blink
    bs[idx["eyeSquintLeft"]] = squint
    bs[idx["eyeSquintRight"]] = squint
    bs[idx["jawOpen"]] = jaw
    return {
        "blendshapes": bs,
        "blink_left": blink,
        "blink_right": blink,
        "blink_min": blink,
        "blink_mean": blink,
        "squint_mean": squint,
        "jaw_open": jaw,
        "brow_down": 0.05,
        "mouth_frown": 0.05,
        "ear_mean": ear,
        "pitch": pitch,
        "yaw": 0.0,
        "roll": 0.0,
        "p_onnx": p_onnx,
    }


class AI2V2Tests(unittest.TestCase):
    def test_ai1_profile_handles_foreground_and_camera_sharpness(self):
        self.assertEqual(select_face([100, 210], "ai1_camera"), 1)
        self.assertIsNone(select_face([100, 199], "ai1_camera"))
        self.assertIsNone(select_face([100, 210], "legacy"))
        cfg = dict(policy="onnx_only", camera_source="esp32", quality_profile="ai1_camera")
        self.assertEqual(extractor_options(cfg)["min_sharpness"], 12)
        self.assertEqual(extractor_options(cfg, 20)["min_sharpness"], 20)

    def test_ai1_profile_uses_pose_and_closed_eyes_as_features(self):
        extractor = AI2V2Extractor.__new__(AI2V2Extractor)
        extractor.use_onnx = False
        extractor.crop_scale = 1.30
        extractor.min_sharpness = 12
        landmarks = [SimpleNamespace(x=x, y=y) for x, y in np.random.default_rng(42).uniform(.2, .8, (478, 2))]
        scores = [SimpleNamespace(category_name=key, score=.9) for key in ("eyeBlinkLeft", "eyeBlinkRight", "jawOpen")]
        result = SimpleNamespace(face_landmarks=[landmarks], face_blendshapes=[scores],
                                 facial_transformation_matrixes=[np.eye(4)])
        extractor.landmarker = SimpleNamespace(detect=lambda _: result)
        frame = np.random.default_rng(7).integers(12, 35, (120, 140, 3), dtype=np.uint8)
        with patch("src.ai2_v2_features._pose_from_matrix", return_value=(60., 47., 0.)):
            extractor.quality_profile = "ai1_accepted"
            obs, reason = extractor.observe(frame)
            self.assertIsNone(reason)
            self.assertEqual((obs["pitch"], obs["yaw"], obs["blink_min"], obs["jaw_open"]), (60., 47., .9, .9))
            extractor.quality_profile = "ai1_camera"
            clean = np.random.default_rng(8).integers(20, 220, frame.shape, dtype=np.uint8)
            self.assertIsNone(extractor.observe(clean)[1])
            self.assertEqual(extractor.observe(np.zeros_like(frame))[1], "BLUR")

    def test_lower_median_aggregation_does_not_add_an_unknown_band(self):
        bundle = dict(policy="onnx_only", threshold=.75, aggregation="median_lower")
        observations = [make_obs(p_onnx=score) for score in (.9, .8, .3)]
        self.assertEqual(decide_triplet_v2(bundle, observations)["label"], "Normal")
        self.assertEqual(decide_triplet_v2(dict(bundle, aggregation="median"), observations)["label"], "Fatigue")

    def test_single_blink_is_normal_and_persistent_cue_is_fatigue(self):
        bundle = {"policy": "onnx_only", "threshold": 0.50, "normal_below": 0.50, "min_flagged_frames": 2}
        normal_open = [make_obs(p_onnx=0.02, blink=0.04) for _ in range(3)]
        single_blink = [make_obs(p_onnx=0.02, blink=0.04), make_obs(p_onnx=0.95, blink=0.80), make_obs(p_onnx=0.03, blink=0.04)]
        two_closed = [make_obs(p_onnx=0.92, blink=0.82), make_obs(p_onnx=0.88, blink=0.79), make_obs(p_onnx=0.05, blink=0.06)]

        self.assertEqual(decide_triplet_v2(bundle, normal_open)["label"], "Normal")
        res_blink = decide_triplet_v2(bundle, single_blink)
        self.assertEqual(res_blink["label"], "Normal")
        self.assertEqual(res_blink["cues"]["eye_closed_frames"], 1)

        res_fatigue = decide_triplet_v2(bundle, two_closed)
        self.assertEqual(res_fatigue["label"], "Fatigue")
        self.assertEqual(res_fatigue["cues"]["flagged_frames"], 2)

    def test_dt_and_order_invariance(self):
        obs_a = [make_obs(p_onnx=0.10, blink=0.10), make_obs(p_onnx=0.85, blink=0.75), make_obs(p_onnx=0.60, blink=0.55)]
        obs_b = [obs_a[2], obs_a[0], obs_a[1]]
        vec_a = summarize_triplet_v2(obs_a)
        vec_b = summarize_triplet_v2(obs_b)
        self.assertEqual(len(vec_a), len(TRIPLET_FEATURE_NAMES))
        np.testing.assert_allclose(vec_a, vec_b)

        bundle = {"policy": "onnx_only", "threshold": 0.55, "normal_below": 0.55, "min_flagged_frames": 2}
        res_a = decide_triplet_v2(bundle, obs_a)
        res_b = decide_triplet_v2(bundle, obs_b)
        self.assertEqual(res_a["label"], res_b["label"])
        self.assertEqual(res_a["fatigue_score"], res_b["fatigue_score"])
        self.assertEqual(res_a["cues"], res_b["cues"])
        self.assertEqual(sorted(res_a["frame_scores"]), sorted(res_b["frame_scores"]))

    def test_invalid_frames_return_unknown(self):
        class FakeExtractor:
            def extract_triplet(self, frames):
                if len(frames) != 3:
                    return None, "NEED_THREE_FRAMES"
                if any(f is None for f in frames):
                    return None, "INVALID_FRAME"
                return [make_obs()] * 3, None

        bundle = {"policy": "onnx_only", "threshold": 0.50, "normal_below": 0.50, "min_flagged_frames": 2}
        out_two = predict_triplet_v2(bundle, FakeExtractor(), [np.zeros((10, 10, 3))])
        self.assertEqual(out_two["label"], "Unknown")
        self.assertEqual(out_two["reason"], "NEED_THREE_FRAMES")
        out_none = predict_triplet_v2(bundle, FakeExtractor(), [None, np.zeros((10, 10, 3)), np.zeros((10, 10, 3))])
        self.assertEqual(out_none["label"], "Unknown")
        self.assertEqual(out_none["reason"], "INVALID_FRAME")

    def test_cue_gate_triggers_on_persistent_eye_or_yawn_only(self):
        bundle = {
            "policy": "onnx_only",
            "threshold": 0.55,
            "normal_below": 0.55,
            "min_flagged_frames": 2,
            "use_cue_gate": True,
        }
        one_blink = [make_obs(p_onnx=0.20, blink=0.80), make_obs(p_onnx=0.10, blink=0.05), make_obs(p_onnx=0.10, blink=0.05)]
        two_closed_low_onnx = [make_obs(p_onnx=0.30, blink=0.70), make_obs(p_onnx=0.30, blink=0.70), make_obs(p_onnx=0.10, blink=0.05)]
        self.assertEqual(decide_triplet_v2(bundle, one_blink)["label"], "Normal")
        self.assertEqual(decide_triplet_v2(bundle, two_closed_low_onnx)["label"], "Fatigue")

    def test_deglare_leaves_clean_crop_unchanged_and_restores_glared_crop(self):
        rng = np.random.default_rng(42)
        clean = rng.integers(5, 220, size=(120, 120, 3), dtype=np.uint8)
        out_clean, trig_clean = _deglare_crop_if_backlit(clean, frame_bright_ratio=0.0)
        self.assertFalse(trig_clean)
        np.testing.assert_array_equal(out_clean, clean)

        glared = np.clip(clean.astype(np.float32) * 0.30 + 75.0, 0, 255).astype(np.uint8)
        out_glared, trig_glared = _deglare_crop_if_backlit(glared, frame_bright_ratio=0.12)
        self.assertTrue(trig_glared)
        self.assertLess(np.percentile(out_glared, 5), np.percentile(glared, 5))
