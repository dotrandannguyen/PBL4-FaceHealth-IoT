import unittest

import numpy as np

from src.ai2_triplet import FEATURE_NAMES, decide, predict_triplet, score_band, summarize_triplet
from src.ai2_triplet_data import sample_plan
from src.ai2_triplet_train import metrics


def observation(ear=0.28, mar=0.08, pitch=0):
    return (ear, ear, mar, pitch, 0, 0, ear, ear)


class TripletTests(unittest.TestCase):
    def test_retrained_probability_band_preserves_abstention_and_legacy_model(self):
        np.testing.assert_array_equal(score_band(np.array([.49, .5, .64, .65]), .5, .65),
                                      ["Normal", "Unknown", "Unknown", "Fatigue"])

        class Model:
            classes_ = ("Normal", "Fatigue")

            def predict_proba(self, features):
                return np.array([[.3, .7]])

        class Extractor:
            def extract(self, frames):
                return summarize_triplet([observation()] * 3), None

        bundle = dict(model=Model(), threshold=.65)
        self.assertEqual(predict_triplet(bundle, Extractor(), [])['label'], "Unknown")
        self.assertEqual(
            predict_triplet(dict(bundle, policy="score_band", normal_below=.65), Extractor(), [])['label'],
            "Fatigue",
        )

    def test_lack_of_smile_blink_and_mild_head_motion_are_not_fatigue(self):
        cases = [
            [observation()] * 3,
            [observation(), observation(ear=0.12), observation()],
            [observation(pitch=-12, mar=0.35)] * 3,
            [observation(mar=0.9)] * 3,
        ]
        x = np.stack([summarize_triplet(case) for case in cases])
        self.assertEqual(x.shape[1], len(FEATURE_NAMES))
        self.assertEqual(decide(np.full(len(x), 0.99), x, 0.75).tolist(), ["Unknown"] * len(x))
        self.assertEqual(decide(np.full(len(x), 0.1), x, 0.75).tolist(), ["Normal"] * len(x))

    def test_persistent_eye_cue_requires_model_threshold(self):
        x = summarize_triplet([observation(ear=0.12)] * 3).reshape(1, -1)
        self.assertEqual(decide(np.array([0.74]), x, 0.75)[0], "Unknown")
        self.assertEqual(decide(np.array([0.75]), x, 0.75)[0], "Fatigue")
        self.assertIsNone(summarize_triplet([observation()] * 2))

    def test_camera_spacing_and_rejections_remain_in_denominator(self):
        plan = sample_plan(30, 4000, 60)
        first = sorted(plan)[:3]
        self.assertEqual(np.diff(first).tolist(), [8, 8])
        report = metrics(np.array(["Normal", "Fatigue"]), np.array(["Normal", "Unknown"]))
        self.assertEqual(report["accuracy_all"], 0.5)
        self.assertEqual(report["accuracy_accepted"], 1.0)
        self.assertEqual(report["fatigue_missed_including_unknown"], 1.0)
