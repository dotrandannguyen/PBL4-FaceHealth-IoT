import unittest

import numpy as np

from src.ai2_temporal import FEATURE_NAMES, TemporalPipeline, WindowSettings, summarize
from src.ai2_features_v2 import FEATURE_NAMES as V2_FEATURE_NAMES, summarize_v2
from src.ai2_temporal_training import split_by_subject


class CountingExtractor:
    def __init__(self):
        self.count = 0

    def extract_features(self, _frame):
        self.count += 1
        return {"ear": 0.30, "mar": 0.05, "pitch": 179, "yaw": 0, "roll": 0}

    def close(self):
        pass


class TemporalFeatureTests(unittest.TestCase):
    def test_temporal_upgrade_counts_sustained_events_and_rejects_missing_faces(self):
        normal = (0.30, 0.10, 0.0, 0.0, 0.0)
        samples = [normal] * 240
        samples[10:17] = [(0.12, 0.10, 0.0, 0.0, 0.0)] * 7
        samples[40:52] = [(0.30, 0.65, 0.0, 0.0, 0.0)] * 12
        coverage, vector = summarize_v2(samples, 12)
        self.assertEqual(coverage, 1)
        features = dict(zip(V2_FEATURE_NAMES, vector, strict=True))
        self.assertEqual(features["long_closure_count"], 1)
        self.assertEqual(features["yawn_count"], 1)
        self.assertIsNone(summarize_v2([None] * 360, 12)[1])
        self.assertEqual(WindowSettings(30, 12).slots, 360)

    def test_blinks_and_sustained_closures_use_sample_time(self):
        samples = [(0.30, 0.05, 0)] * 144
        samples[10:12] = [(0.12, 0.05, 0)] * 2
        samples[20:28] = [(0.12, 0.05, 0)] * 8
        coverage, vector = summarize(samples, 12)
        features = dict(zip(FEATURE_NAMES, vector))
        self.assertEqual(coverage, 1)
        self.assertAlmostEqual(features["perclos_ear_proxy"], 8 / 144)
        self.assertAlmostEqual(features["blink_rate_per_min"], 5)
        self.assertAlmostEqual(features["blink_mean_seconds"], 2 / 12)
        self.assertAlmostEqual(features["longest_eye_closure_seconds"], 8 / 12)

    def test_input_frames_are_sampled_once_per_slot_and_large_gaps_invalidate(self):
        extractor = CountingExtractor()
        frame = np.zeros((16, 16, 3))
        with TemporalPipeline(WindowSettings(), extractor=extractor) as pipeline:
            results = [pipeline.feed(frame, index / 24) for index in range(288)]
            usable = [result for result in results if result is not None]
            self.assertEqual(extractor.count, 144)
            self.assertEqual(len(usable), 1)
            self.assertEqual(usable[0].coverage, 1)
            self.assertAlmostEqual(usable[0].end, 12)
            self.assertIsNone(pipeline.feed(frame, 40).features)

    def test_explicit_holdout_keeps_all_clips_of_each_person_together(self):
        subjects = np.repeat(["P1", "P2", "P3"], 4)
        labels = np.tile(["Normal", "Normal", "Fatigue", "Fatigue"], 3)
        train, test = split_by_subject(subjects, labels, ["P3"])
        self.assertEqual(set(subjects[train]), {"P1", "P2"})
        self.assertEqual(set(subjects[test]), {"P3"})
        self.assertEqual(set(labels[test]), {"Normal", "Fatigue"})


if __name__ == "__main__":
    unittest.main()
