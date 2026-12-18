"""Feature extraction for AI2 v2: MediaPipe 52 ARKit blendshapes + MobileViT-v2 ONNX."""

from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

from .ai2_triplet import eye_measure
from .status_features import LEFT_EYE_INDICES, RIGHT_EYE_INDICES

SCHEMA_V2 = "pbl4-ai2-v2"
V2_RUN_DIR = Path(__file__).resolve().parents[2] / ".pbl4-run" / "ai2-v2"
DEFAULT_TASK_PATH = V2_RUN_DIR / "face_landmarker.task"
DEFAULT_ONNX_PATH = V2_RUN_DIR / "drowsiness_mobilevitv2.onnx"
DEFAULT_META_PATH = V2_RUN_DIR / "onnx_meta.json"
QUALITY_PROFILES = ("legacy", "ai1_camera", "ai1_accepted")


def select_face(areas, quality_profile):
    if len(areas) == 1:
        return 0
    if len(areas) < 2 or quality_profile == "legacy":
        return None
    first, second = sorted(range(len(areas)), key=areas.__getitem__, reverse=True)[:2]
    return first if areas[first] > 0 and areas[first] >= 2 * areas[second] else None

BLENDSHAPE_NAMES = (
    "_neutral", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft",
    "browOuterUpRight", "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight",
    "mouthClose", "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthFunnel", "mouthLeft", "mouthLowerDownLeft",
    "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight", "mouthPucker",
    "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
    "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft",
    "mouthStretchRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "noseSneerLeft", "noseSneerRight",
)
_BLENDSHAPE_INDEX = {name: i for i, name in enumerate(BLENDSHAPE_NAMES)}

SUMMARY_KEYS = (
    "blink_left", "blink_right", "blink_min", "blink_mean",
    "squint_mean", "jaw_open", "brow_down", "mouth_frown",
    "ear_mean", "pitch", "yaw", "roll",
)

# Compact, dt-invariant triplet feature vector (order-independent statistics across 3 frames)
AGG_STATS = ("mean", "min", "max", "median", "std")
COMPACT_BLENDSHAPE_KEYS = (
    "eyeBlinkLeft", "eyeBlinkRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "jawOpen", "mouthClose",
    "browDownLeft", "browDownRight", "browInnerUp",
    "mouthFrownLeft", "mouthFrownRight", "mouthSmileLeft", "mouthSmileRight",
    "cheekSquintLeft", "cheekSquintRight",
)
TRIPLET_FEATURE_NAMES = (
    tuple(f"{key}_{stat}" for key in COMPACT_BLENDSHAPE_KEYS for stat in AGG_STATS)
    + tuple(f"{key}_{stat}" for key in ("blink_min", "ear_mean", "pitch", "yaw", "roll") for stat in AGG_STATS)
    + ("eye_closed_frames", "yawn_frames", "mouth_open_frames")
)


def _pose_from_matrix(matrix) -> tuple[float, float, float]:
    r = np.asarray(matrix, dtype=np.float64)[:3, :3]
    pitch = float(np.degrees(np.arctan2(r[2, 1], r[2, 2])))
    yaw = float(np.degrees(np.arctan2(-r[2, 0], np.hypot(r[0, 0], r[1, 0]))))
    roll = float(np.degrees(np.arctan2(r[1, 0], r[0, 0])))
    return pitch, yaw, roll


def _face_crop_square(frame: np.ndarray, pts: np.ndarray, scale: float) -> np.ndarray | None:
    h, w = frame.shape[:2]
    x1, y1 = pts.min(axis=0)
    x2, y2 = pts.max(axis=0)
    cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    side = max(x2 - x1, y2 - y1) * scale
    if side < 16:
        return None
    sx1 = max(0, int(round(cx - side * 0.5)))
    sy1 = max(0, int(round(cy - side * 0.5)))
    sx2 = min(w, int(round(cx + side * 0.5)))
    sy2 = min(h, int(round(cy + side * 0.5)))
    crop = frame[sy1:sy2, sx1:sx2]
    return crop if crop.size else None


def _deglare_crop_if_backlit(crop: np.ndarray, frame_bright_ratio: float = 0.0) -> tuple[np.ndarray, bool]:
    """Restore local black-level and contrast only when backlight veiling glare washes out the face."""
    h, w = crop.shape[:2]
    if h < 24 or w < 24:
        return crop, False
    inner = crop[int(h * 0.18):int(h * 0.85), int(w * 0.18):int(w * 0.82)]
    if not inner.size:
        return crop, False
    y_inner = cv2.cvtColor(inner, cv2.COLOR_BGR2YCrCb)[:, :, 0].astype(np.float32)
    p5, p50, p95 = (float(v) for v in np.percentile(y_inner, [5, 50, 95]))
    std = float(y_inner.std())
    spread = p95 - p5
    is_backlit = (
        (frame_bright_ratio >= 0.04 and p5 >= 48.0 and p50 <= 135.0)
        or (p5 >= 58.0 and (std <= 30.0 or spread <= 95.0))
    )
    if not is_backlit:
        return crop, False

    ycrcb = cv2.cvtColor(crop, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    y = ycrcb[:, :, 0]
    target_lo = 18.0
    target_hi = max(p95, min(225.0, target_lo + max(spread * 1.85, 140.0)))
    if spread > 8.0:
        ycrcb[:, :, 0] = np.clip((y - p5) * ((target_hi - target_lo) / spread) + target_lo, 0.0, 255.0)
    out = cv2.cvtColor(ycrcb.astype(np.uint8), cv2.COLOR_YCrCb2BGR)
    lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(6, 6)).apply(l)
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR), True


def summarize_triplet_v2(observations: list[dict]) -> np.ndarray | None:
    """Summarize 3 frame observations into a dt-invariant feature vector."""
    if len(observations) != 3:
        return None
    values = []
    for key in COMPACT_BLENDSHAPE_KEYS:
        idx = _BLENDSHAPE_INDEX[key]
        sig = np.array([obs["blendshapes"][idx] for obs in observations], dtype=np.float64)
        values.extend((sig.mean(), sig.min(), sig.max(), float(np.median(sig)), sig.std()))
    for key in ("blink_min", "ear_mean", "pitch", "yaw", "roll"):
        sig = np.array([obs[key] for obs in observations], dtype=np.float64)
        values.extend((sig.mean(), sig.min(), sig.max(), float(np.median(sig)), sig.std()))
    eye_closed = sum(1 for obs in observations if obs["blink_min"] >= 0.55)
    yawn_frames = sum(1 for obs in observations if obs["jaw_open"] >= 0.50 and obs["squint_mean"] >= 0.20)
    mouth_open = sum(1 for obs in observations if obs["jaw_open"] >= 0.45)
    values.extend((float(eye_closed), float(yawn_frames), float(mouth_open)))
    arr = np.asarray(values, dtype=np.float64)
    return arr if np.isfinite(arr).all() else None


class AI2V2Extractor:
    """Per-frame quality gate, 52 ARKit blendshapes, and MobileViT-v2 ONNX scorer."""

    def __init__(
        self,
        *,
        task_path: Path | str = DEFAULT_TASK_PATH,
        onnx_path: Path | str = DEFAULT_ONNX_PATH,
        meta_path: Path | str = DEFAULT_META_PATH,
        use_onnx: bool = True,
        min_sharpness: float = 20.0,
        intra_threads: int | None = None,
        quality_profile: str = "legacy",
    ):
        if quality_profile not in QUALITY_PROFILES:
            raise ValueError(f"Unsupported quality profile: {quality_profile}")
        self.quality_profile = quality_profile
        self.min_sharpness = float(min_sharpness)
        self.use_onnx = bool(use_onnx)
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
        self.input_size = tuple(int(v) for v in meta["input_size"])
        self.mean = np.asarray(meta["mean"], dtype=np.float32)
        self.std = np.asarray(meta["std"], dtype=np.float32)
        self.drowsy_index = int(meta["drowsy_class_index"])
        self.crop_scale = float(meta.get("crop_margin_scale", 1.30))

        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(task_path)),
            running_mode=mp.tasks.vision.RunningMode.IMAGE,
            num_faces=2,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self.landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)
        self.session = None
        self.input_name = None
        if self.use_onnx:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.inter_op_num_threads = 1
            if intra_threads is not None:
                opts.intra_op_num_threads = int(intra_threads)
            self.session = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
            self.input_name = self.session.get_inputs()[0].name

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.landmarker is not None:
            self.landmarker.close()
            self.landmarker = None

    def _preprocess_crop(self, crop: np.ndarray) -> np.ndarray:
        resized = cv2.resize(crop, self.input_size, interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        norm = (rgb - self.mean) / self.std
        return np.transpose(norm, (2, 0, 1))

    def score_crops(self, crops: list[np.ndarray]) -> list[float]:
        if not self.use_onnx or self.session is None or not crops:
            return []
        batch = np.stack([self._preprocess_crop(c) for c in crops], axis=0).astype(np.float32)
        logits = self.session.run(None, {self.input_name: batch})[0]
        shifted = logits - np.max(logits, axis=-1, keepdims=True)
        probs = np.exp(shifted)
        probs /= probs.sum(axis=-1, keepdims=True)
        return [float(p) for p in probs[:, self.drowsy_index]]

    def observe(self, frame: np.ndarray, *, with_onnx: bool | None = None) -> tuple[dict | None, str | None]:
        """Validate one BGR frame and extract 52 blendshapes, pose, EAR, and optional ONNX score."""
        if frame is None or not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
            return None, "INVALID_FRAME"
        original = frame
        h, w = frame.shape[:2]
        if w > 640:
            frame = cv2.resize(frame, (640, max(1, round(h * 640 / w))), interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = self.landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not res.face_landmarks or not res.face_blendshapes:
            return None, "FACE_NOT_USABLE"
        candidates = [np.array([(lm.x * w, lm.y * h) for lm in face], dtype=np.float64)
                      for face in res.face_landmarks]
        if any(len(points) < 468 or not np.isfinite(points).all() for points in candidates):
            return None, "LANDMARK_QUALITY"
        index = select_face([float(np.prod(np.ptp(points, axis=0))) for points in candidates], self.quality_profile)
        if index is None:
            return None, "FACE_NOT_USABLE"
        pts = candidates[index]

        x1, y1 = np.maximum(0, np.floor(pts.min(axis=0))).astype(int)
        x2, y2 = np.minimum([w, h], np.ceil(pts.max(axis=0))).astype(int)
        if x2 <= x1 or y2 <= y1:
            return None, "LANDMARK_QUALITY"
        legacy = self.quality_profile == "legacy"
        if legacy and (x2 - x1 < 48 or y2 - y1 < 48):
            return None, "FACE_TOO_SMALL"

        gray = cv2.cvtColor(cv2.resize(frame[y1:y2, x1:x2], (128, 160)), cv2.COLOR_BGR2GRAY)
        brightness = float(gray.mean())
        if legacy and not 25.0 <= brightness <= 240.0:
            return None, "LIGHTING"
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        native_sharpness = sharpness
        if not legacy:
            oh, ow = original.shape[:2]
            ox1, oy1 = np.maximum(0, np.rint(pts.min(axis=0) * [ow / w, oh / h])).astype(int)
            ox2, oy2 = np.minimum([ow, oh], np.rint(pts.max(axis=0) * [ow / w, oh / h])).astype(int)
            area = original[oy1:oy2, ox1:ox2]
            native_gray = cv2.cvtColor(cv2.resize(area, (128, 160)), cv2.COLOR_BGR2GRAY) if area.size else None
            native_sharpness = float(cv2.Laplacian(native_gray, cv2.CV_64F).var()) if native_gray is not None else 0.
        if self.quality_profile != "ai1_accepted" and (not math.isfinite(native_sharpness)
                                                      or native_sharpness < self.min_sharpness):
            return None, "BLUR"

        if not res.facial_transformation_matrixes:
            return None, "LANDMARK_QUALITY"
        pitch, yaw, roll = _pose_from_matrix(res.facial_transformation_matrixes[index])
        if not all(math.isfinite(v) for v in (pitch, yaw, roll)):
            return None, "LANDMARK_QUALITY"
        if legacy and (abs(yaw) > 45.0 or abs(pitch) > 55.0):
            return None, "EXTREME_POSE"

        ear_l, _ = eye_measure(pts[LEFT_EYE_INDICES])
        ear_r, _ = eye_measure(pts[RIGHT_EYE_INDICES])
        ear_mean = float(0.5 * (ear_l + ear_r))
        if not math.isfinite(ear_mean):
            return None, "LANDMARK_QUALITY"

        bs_vec = [0.0] * len(BLENDSHAPE_NAMES)
        for cat in res.face_blendshapes[index]:
            idx = _BLENDSHAPE_INDEX.get(cat.category_name)
            if idx is not None:
                bs_vec[idx] = float(cat.score)

        crop = _face_crop_square(frame, pts, self.crop_scale)
        if crop is None:
            return None, "FACE_TOO_SMALL"
        frame_bright_ratio = float((cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) >= 240).mean())
        crop, backlit_restored = _deglare_crop_if_backlit(crop, frame_bright_ratio)

        blink_l = bs_vec[_BLENDSHAPE_INDEX["eyeBlinkLeft"]]
        blink_r = bs_vec[_BLENDSHAPE_INDEX["eyeBlinkRight"]]
        squint = 0.5 * (bs_vec[_BLENDSHAPE_INDEX["eyeSquintLeft"]] + bs_vec[_BLENDSHAPE_INDEX["eyeSquintRight"]])
        brow_down = 0.5 * (bs_vec[_BLENDSHAPE_INDEX["browDownLeft"]] + bs_vec[_BLENDSHAPE_INDEX["browDownRight"]])
        mouth_frown = 0.5 * (bs_vec[_BLENDSHAPE_INDEX["mouthFrownLeft"]] + bs_vec[_BLENDSHAPE_INDEX["mouthFrownRight"]])

        obs = {
            "blendshapes": bs_vec,
            "blink_left": blink_l,
            "blink_right": blink_r,
            "blink_min": min(blink_l, blink_r),
            "blink_mean": 0.5 * (blink_l + blink_r),
            "squint_mean": squint,
            "jaw_open": bs_vec[_BLENDSHAPE_INDEX["jawOpen"]],
            "brow_down": brow_down,
            "mouth_frown": mouth_frown,
            "ear_mean": ear_mean,
            "pitch": pitch,
            "yaw": yaw,
            "roll": roll,
            "sharpness": sharpness,
            "native_sharpness": native_sharpness,
            "brightness": brightness,
            "backlit_restored": backlit_restored,
            "bbox": [int(x1), int(y1), int(x2), int(y2)],
            "_crop": crop,
            "p_onnx": None,
        }
        run_onnx = self.use_onnx if with_onnx is None else bool(with_onnx)
        if run_onnx:
            obs["p_onnx"] = self.score_crops([crop])[0]
        return obs, None

    def extract_triplet(self, frames: list[np.ndarray]) -> tuple[list[dict] | None, str | None]:
        """Validate 3 chronological frames and run batched ONNX inference."""
        if not isinstance(frames, (list, tuple)) or len(frames) != 3:
            return None, "NEED_THREE_FRAMES"
        observations = []
        for frame in frames:
            obs, reason = self.observe(frame, with_onnx=False)
            if obs is None:
                return None, reason
            observations.append(obs)
        if self.use_onnx:
            scores = self.score_crops([obs.pop("_crop") for obs in observations])
            for obs, score in zip(observations, scores):
                obs["p_onnx"] = score
        else:
            for obs in observations:
                obs.pop("_crop", None)
        return observations, None
