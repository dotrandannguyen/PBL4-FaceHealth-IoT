import unittest

import numpy as np

from src.ai2_v2_features import (
    BLENDSHAPE_NAMES,
    TRIPLET_FEATURE_NAMES,
    _deglare_crop_if_backlit,
    summarize_triplet_v2,
)
from src.ai2_v2_infer import decide_triplet_v2, predict_triplet_v2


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
