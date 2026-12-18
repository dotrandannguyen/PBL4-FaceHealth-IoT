"""Shared timestamped Face Mesh feature pipeline for AI2 video and webcam."""

from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from .sequence_features import usable_observation


SCHEMA = "pbl4-ai2-temporal-v1"
LABELS = ("Normal", "Fatigue")
FEATURE_NAMES = (
    "ear_p10", "ear_median", "ear_p90", "ear_std",
    "mar_median", "mar_p90", "mar_std",
    "perclos_ear_proxy", "blink_rate_per_min", "blink_mean_seconds",
    "blink_max_seconds", "longest_eye_closure_seconds",
    "pitch_median_deg", "pitch_std_deg", "pitch_iqr_deg",
)
MIN_COVERAGE = 0.8


@dataclass(frozen=True)
class WindowSettings:
    seconds: int = 12
    fps: int = 12

    def __post_init__(self):
        if type(self.seconds) is not int or type(self.fps) is not int:
            raise ValueError("Window seconds and sampling FPS must be integers")
        if not 10 <= self.seconds <= 30 or not 10 <= self.fps <= 15:
            raise ValueError("Window seconds must be in [10, 30] and sampling FPS in [10, 15]")

    @property
    def slots(self):
        return self.seconds * self.fps


@dataclass(frozen=True)
class WindowResult:
    start: float
    end: float
    coverage: float
    features: tuple | None


def summarize(samples, fps):
    observed = np.array([sample if sample is not None else (np.nan,) * 3 for sample in samples])
    valid = np.isfinite(observed).all(axis=1)
    coverage = float(valid.mean())
    if coverage < MIN_COVERAGE:
        return coverage, None

    ear, mar, pitch = observed[valid].T
    ear_p10, ear_median, ear_p90 = np.percentile(ear, [10, 50, 90])
    # The EAR cutoff estimates closure using the open-eye portion of this window.
    # It is a landmark-based PERCLOS proxy, not a measurement of pupil occlusion.
    cutoff = float(np.clip(0.70 * ear_p90, 0.14, 0.22))
    closed = valid & (observed[:, 0] < cutoff)
    edges = np.flatnonzero(np.diff(np.r_[False, closed, False]))
    blink_durations = []
    sustained_samples = 0
    longest_closure = 0
    for start, stop in zip(edges[::2], edges[1::2]):
        duration = (stop - start) / fps
        longest_closure = max(longest_closure, duration)
        if duration >= 0.25:
            sustained_samples += stop - start
        # A missing sample or the edge of a window cannot complete a blink.
        if start > 0 and stop < len(closed) and valid[start - 1] and valid[stop] and duration <= 0.5:
            blink_durations.append(duration)

    pitch_p25, pitch_median, pitch_p75 = np.percentile(pitch, [25, 50, 75])
    features = (
        ear_p10, ear_median, ear_p90, ear.std(),
        np.median(mar), np.percentile(mar, 90), mar.std(),
        sustained_samples / valid.sum(), len(blink_durations) * 60 * fps / valid.sum(),
        np.mean(blink_durations) if blink_durations else 0.0, max(blink_durations, default=0.0),
        longest_closure, pitch_median, pitch.std(), pitch_p75 - pitch_p25,
    )
    return coverage, tuple(float(value) for value in features)


class TemporalPipeline:
    def __init__(self, settings, *, hop_seconds=None, extractor=None):
        self.settings = settings
        self.hop = (settings.seconds if hop_seconds is None else hop_seconds) * settings.fps
        if type(self.hop) is not int or not 1 <= self.hop <= settings.slots:
            raise ValueError("Invalid hop length")
        if extractor is None:
            from .status_features import StatusFeatureExtractor
            extractor = StatusFeatureExtractor(require_single_face=True)
        self.extractor = extractor
        self.samples = deque(maxlen=settings.slots)
        self.origin = None
        self.last_slot = -1
        self.next_result = settings.slots - 1
        self.last_observation = None
        self.sampled_frames = 0
        self.valid_frames = 0

    def close(self):
        self.extractor.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def ready_fraction(self):
        return len(self.samples) / self.settings.slots

    def make_sample(self, observation):
        pitch = (observation["pitch"] % 360) - 180
        return observation["ear"], observation["mar"], pitch

    def summarize_window(self):
        return summarize(self.samples, self.settings.fps)

    def feed(self, frame, timestamp):
        if self.origin is None:
            self.origin = timestamp
        slot = math.floor((timestamp - self.origin) * self.settings.fps + 1e-6)
        if slot <= self.last_slot:
            return None
        missing = min(slot - self.last_slot - 1, self.settings.slots)
        self.samples.extend([None] * missing)
        self.last_slot = slot

        observation = None
        if frame is not None:
            self.sampled_frames += 1
            if frame.shape[1] > 640:
                import cv2
                height = round(640 * frame.shape[0] / frame.shape[1])
                frame = cv2.resize(frame, (640, max(1, height)), interpolation=cv2.INTER_AREA)
            observation = usable_observation(self.extractor.extract_features(frame), max_yaw=45, max_pitch=55)
        sample = None
        if observation:
            self.valid_frames += 1
            sample = self.make_sample(observation)
        self.last_observation = sample
        self.samples.append(sample)
        if slot < self.next_result or len(self.samples) < self.settings.slots:
            return None
        self.next_result = slot + self.hop
        coverage, features = self.summarize_window()
        end = self.origin + (slot + 1) / self.settings.fps
        return WindowResult(end - self.settings.seconds, end, coverage, features)
