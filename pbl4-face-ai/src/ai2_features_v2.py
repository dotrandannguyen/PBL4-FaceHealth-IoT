"""AI2 observables computed identically from cached slots and live frames."""

import numpy as np

from .ai2_temporal import FEATURE_NAMES as BASE_FEATURES, TemporalPipeline, summarize

SCHEMA = "pbl4-ai2-temporal-v2"
FEATURE_NAMES = BASE_FEATURES + (
    "ear_mean", "ear_min", "ear_p10_relative", "ear_std_relative",
    "mar_mean", "mar_max", "mar_excursion", "long_closure_count", "yawn_count",
    "pitch_mean", "roll_std", "roll_iqr", "yaw_std", "yaw_iqr",
)


def runs(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)


def summarize_v2(samples, fps):
    matrix = np.asarray([sample if sample is not None else (np.nan,) * 5 for sample in samples])
    coverage, base = summarize(matrix[:, :3], fps)
    if base is None:
        return coverage, None
    valid = np.isfinite(matrix).all(axis=1)
    ear, mar, pitch, roll, yaw = matrix[valid].T
    reference = max(base[2], 0.01)
    closed = valid & (matrix[:, 0] < np.clip(0.7 * reference, 0.14, 0.22))
    open_mouth = valid & (matrix[:, 1] > max(0.50, float(np.median(mar)) + 0.20))
    long_count = sum(end - start >= fps * 0.5 for start, end in runs(closed))
    yawn_count = sum(end - start >= fps * 0.8 for start, end in runs(open_mouth))
    extra = (ear.mean(), ear.min(), base[0] / reference, ear.std() / reference,
             mar.mean(), mar.max(), base[5] - base[4], long_count, yawn_count,
             pitch.mean(), roll.std(), np.diff(np.percentile(roll, [25, 75]))[0],
             yaw.std(), np.diff(np.percentile(yaw, [25, 75]))[0])
    return coverage, base + tuple(map(float, extra))


class TemporalPipelineV2(TemporalPipeline):
    def make_sample(self, observation):
        return super().make_sample(observation) + (observation["roll"], observation["yaw"])

    def summarize_window(self):
        return summarize_v2(self.samples, self.settings.fps)
