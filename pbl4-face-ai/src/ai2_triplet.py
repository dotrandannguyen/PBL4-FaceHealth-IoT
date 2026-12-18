"""Shared three-snapshot feature contract and cautious decision policy."""

import cv2
import numpy as np

from .status_features import LEFT_EYE_INDICES, RIGHT_EYE_INDICES, StatusFeatureExtractor

SCHEMA = "pbl4-ai2-triplet-v1"
INTERVAL = 0.25
LABELS = ("Normal", "Fatigue")
CHANNELS = ("ear_left", "ear_right", "mar", "pitch", "yaw", "roll",
            "relative_eye_opening", "eye_asymmetry", "lid_gap")
STATS = ("mean", "min", "max", "median", "std", "range", "delta", "max_step")
FEATURE_NAMES = tuple(f"{channel}_{stat}" for channel in CHANNELS for stat in STATS) + (
    "both_eyes_low_count", "wide_mouth_count", "low_eye_wide_mouth_count",
)


def eye_measure(points):
    width = np.linalg.norm(points[0] - points[3])
    if width <= 0:
        return np.nan, np.nan
    first = np.linalg.norm(points[1] - points[5]) / width
    second = np.linalg.norm(points[2] - points[4]) / width
    return (first + second) / 2, min(first, second)


def summarize_triplet(observations):
    values = np.asarray(observations, dtype=np.float64)
    if values.shape != (3, 8) or not np.isfinite(values).all():
        return None
    left, right, mar, pitch, yaw, roll, left_gap, right_gap = values.T
    mean_eye = (left + right) / 2
    low_eye = (left < 0.19) & (right < 0.19)
    wide_mouth = mar >= 0.65
    features = []
    channels = (left, right, mar, pitch, yaw, roll, mean_eye / max(mean_eye.max(), 0.01),
                abs(left - right) / np.maximum(mean_eye, 0.01), (left_gap + right_gap) / 2)
    for signal in channels:
        features.extend((signal.mean(), signal.min(), signal.max(), np.median(signal), signal.std(),
                         np.ptp(signal), signal[-1] - signal[0], np.max(abs(np.diff(signal)))))
    features.extend((low_eye.sum(), wide_mouth.sum(), ((left < 0.215) & (right < 0.215) & wide_mouth).sum()))
    return np.asarray(features, dtype=np.float64)


def strong_evidence(features):
    # A single blink, an isolated open mouth or head angle alone does not qualify.
    low_eye, wide_mouth, together = np.asarray(features)[..., -3:].T
    return (low_eye >= 2) | ((wide_mouth == 3) & (together >= 2))


def fatigue_scores(model, features):
    index = list(model.classes_).index("Fatigue")
    return model.predict_proba(features)[:, index]


def decide(scores, features, threshold):
    evidence = strong_evidence(features)
    return np.where(evidence & (scores >= threshold), "Fatigue",
                    np.where(evidence | (scores >= threshold), "Unknown", "Normal"))


def score_band(scores, lower, upper):
    """Use validation-selected thresholds on the model's score."""
    return np.where(scores >= upper, "Fatigue", np.where(scores < lower, "Normal", "Unknown"))


class TripletExtractor:
    def __init__(self):
        self.mesh = StatusFeatureExtractor(require_single_face=True, static_image_mode=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.mesh.close()

    def observe(self, frame):
        if frame is None or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
            return None, "INVALID_FRAME"
        h, w = frame.shape[:2]
        if w > 640:
            frame = cv2.resize(frame, (640, max(1, round(h * 640 / w))), interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]
        observation = self.mesh.extract_features(frame)
        if observation is None:
            return None, "FACE_NOT_USABLE"
        pts = observation["pts"]
        x1, y1 = np.maximum(0, np.floor(pts.min(axis=0))).astype(int)
        x2, y2 = np.minimum([w, h], np.ceil(pts.max(axis=0))).astype(int)
        if x2 - x1 < 48 or y2 - y1 < 48:
            return None, "FACE_TOO_SMALL"
        gray = cv2.cvtColor(cv2.resize(frame[y1:y2, x1:x2], (128, 160)), cv2.COLOR_BGR2GRAY)
        if not 25 <= gray.mean() <= 240:
            return None, "LIGHTING"
        if cv2.Laplacian(gray, cv2.CV_64F).var() < 20:
            return None, "BLUR"
        pitch = observation["pitch"] % 360 - 180
        yaw, roll = observation["yaw"], observation["roll"]
        if abs(yaw) > 45 or abs(pitch) > 55:
            return None, "EXTREME_POSE"
        left, left_gap = eye_measure(pts[LEFT_EYE_INDICES])
        right, right_gap = eye_measure(pts[RIGHT_EYE_INDICES])
        values = (left, right, observation["mar"], pitch, yaw, roll, left_gap, right_gap)
        if not np.isfinite(values).all():
            return None, "LANDMARK_QUALITY"
        return values, None

    def extract(self, frames):
        if len(frames) != 3:
            return None, "NEED_THREE_FRAMES"
        observations = []
        for frame in frames:
            values, reason = self.observe(frame)
            if values is None:
                return None, reason
            observations.append(values)
        return summarize_triplet(observations), None


def predict_triplet(bundle, extractor, frames):
    features, reason = extractor.extract(frames)
    if features is None:
        return {"label": "Unknown", "reason": reason, "fatigue_score": None}
    x = features.reshape(1, -1)
    score = fatigue_scores(bundle["model"], x)
    if bundle.get("policy") == "score_band":
        label = str(score_band(score, bundle["normal_below"], bundle["threshold"])[0])
    else:
        label = str(decide(score, x, bundle["threshold"])[0])
    return {"label": label, "reason": "LOW_OR_INCONSISTENT_EVIDENCE" if label == "Unknown" else None,
            "fatigue_score": float(score[0])}
