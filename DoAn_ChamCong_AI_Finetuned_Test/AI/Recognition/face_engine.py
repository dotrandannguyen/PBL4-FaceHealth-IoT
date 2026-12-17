"""InsightFace buffalo_l detection, embedding extraction, and head-pose estimation."""

import hashlib
import logging
import os
from pathlib import Path
import numpy as np
import threading
import inspect
import cv2


PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PACK_NAME = "buffalo_l"  # SCRFD detector and original recognition fallback
MODEL_PROFILE = os.getenv("FACE_MODEL", "finetuned").strip().lower()
if MODEL_PROFILE not in {"finetuned", "original"}:
    raise RuntimeError("FACE_MODEL must be 'finetuned' or 'original'.")
MODEL_NAME = f"buffalo_l_{MODEL_PROFILE}"
EMBEDDING_DIMENSIONS = 512
ACTIVE_MODEL_SHA256 = None
FINETUNED_MODEL_RELATIVE_PATH = Path("models/finetuned/iresnet50_arcface_final.onnx")
ORIGINAL_MODEL_RELATIVE_PATH = Path("models/buffalo_l/w600k_r50.onnx")
EXPECTED_MODEL_SHA256 = {
    "finetuned": "38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373",
    "original": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
}
DETECTION_MIN_SCORE = 0.5
# Enrollment lowers SCRFD's candidate floor only while checking face count. A
# captured face still has to pass ENROLLMENT_MIN_SCORE in the quality gate.
ENROLLMENT_DETECTION_FLOOR = 0.25
ENROLLMENT_MIN_SCORE = 0.65

# Generic 3D face reference ordered like InsightFace's five-point landmarks:
# image-left eye, image-right eye, nose, image-left mouth, image-right mouth.
_POSE_MODEL_POINTS = np.asarray([
    [-32.0, 32.0, 28.0],
    [32.0, 32.0, 28.0],
    [0.0, 0.0, 0.0],
    [-23.0, -30.0, 20.0],
    [23.0, -30.0, 20.0],
], dtype=np.float64)


def estimate_head_pose(keypoints, frame_shape):
    """Estimate a raw solvePnP orientation from InsightFace's ordered five points.

    Camera coordinates use image X right, image Y down and Z away from the lens;
    the generic face model uses a different frontal-axis convention.  Therefore
    the returned legacy yaw/pitch are diagnostic raw Euler values, not a
    camera-calibrated pose.  Standalone guided enrollment calibrates the returned
    rotation matrix against the user's stable frontal reference.
    """
    points = np.asarray(keypoints, dtype=np.float64)
    if points.shape != (5, 2) or not np.all(np.isfinite(points)):
        raise ValueError("Expected five finite 2D face keypoints.")

    height, width = frame_shape[:2]
    focal = float(width)
    camera = np.asarray([
        [focal, 0.0, width / 2.0],
        [0.0, focal, height / 2.0],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    distortion = np.zeros((4, 1), dtype=np.float64)
    ok, rotation_vector, translation_vector = cv2.solvePnP(
        _POSE_MODEL_POINTS,
        points,
        camera,
        distortion,
        flags=cv2.SOLVEPNP_SQPNP,
    )
    if not ok:
        raise ValueError("Could not estimate head pose from face keypoints.")

    rotation, _ = cv2.Rodrigues(rotation_vector)
    yaw = np.degrees(np.arctan2(-rotation[2, 0], np.hypot(rotation[0, 0], rotation[1, 0])))
    pitch = np.degrees(np.arctan2(rotation[2, 1], rotation[2, 2]))
    reprojected, _ = cv2.projectPoints(
        _POSE_MODEL_POINTS, rotation_vector, translation_vector, camera, distortion
    )
    residuals = reprojected.reshape(-1, 2) - points
    reprojection_error = float(np.sqrt(np.mean(np.sum(residuals * residuals, axis=1))))
    camera_points = _POSE_MODEL_POINTS @ rotation.T + translation_vector.reshape(1, 3)
    if (not np.all(np.isfinite(rotation)) or not np.all(np.isfinite(translation_vector))
            or not np.isfinite(reprojection_error)):
        raise ValueError("Head pose solution is not finite.")
    return {
        "yaw": float(yaw),
        "pitch": float(pitch),
        "raw_yaw": float(yaw),
        "raw_pitch": float(pitch),
        "rotation_matrix": rotation.astype(np.float64).tolist(),
        "reprojection_error_px": reprojection_error,
        "positive_depth": bool(np.all(camera_points[:, 2] > 0.0)),
    }


def classify_head_pose(yaw, pitch):
    """Map landmark-derived yaw/pitch angles to the five enrollment poses."""
    yaw, pitch = float(yaw), float(pitch)
    if not np.isfinite(yaw) or not np.isfinite(pitch):
        return "unknown"
    if abs(yaw) <= 12 and abs(pitch) <= 12:
        return "frontal"
    if 15 <= yaw <= 40 and abs(pitch) <= 18:
        return "left"
    if -40 <= yaw <= -15 and abs(pitch) <= 18:
        return "right"
    if 12 <= pitch <= 35 and abs(yaw) <= 15:
        return "up"
    if -35 <= pitch <= -12 and abs(yaw) <= 15:
        return "down"
    return "between"


def assess_capture_quality(frame, face, center_tolerance=(0.18, 0.16),
                           max_size_ratio=(1.15, 1.08), edge_margin_ratio=0.0):
    """Check the source AI1 enrollment gates on the exact frame being captured."""
    def rejected(instruction):
        return {"ready": False, "instruction": instruction}
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        return rejected("Ảnh camera không hợp lệ.")

    height, width = frame.shape[:2]
    try:
        box = np.asarray(face.get("bbox"), dtype=np.float64).reshape(-1)
        score = float(face.get("detection_score"))
    except (TypeError, ValueError):
        return rejected("Chưa trích xuất được khuôn mặt rõ nét.")
    if box.size != 4 or not np.all(np.isfinite(box)) or not np.isfinite(score):
        return rejected("Chưa trích xuất được khuôn mặt rõ nét.")
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1 or x1 < 0 or y1 < 0 or x2 > width or y2 > height:
        return rejected("Đặt toàn bộ khuôn mặt trong khung hình.")
    if score < ENROLLMENT_MIN_SCORE:
        return rejected("Khuôn mặt chưa rõ. Nhìn vào camera và tăng ánh sáng.")

    try:
        tolerance_x, tolerance_y = [float(value) for value in center_tolerance]
    except (TypeError, ValueError):
        return rejected("Cấu hình vùng trung tâm không hợp lệ.")
    if (not np.isfinite(tolerance_x) or not np.isfinite(tolerance_y)
            or tolerance_x < 0 or tolerance_y < 0):
        return rejected("Cấu hình vùng trung tâm không hợp lệ.")
    try:
        max_width_ratio, max_height_ratio = [float(value) for value in max_size_ratio]
    except (TypeError, ValueError):
        return rejected("Cấu hình kích thước khuôn mặt không hợp lệ.")
    if (not np.isfinite(max_width_ratio) or not np.isfinite(max_height_ratio)
            or max_width_ratio <= 0 or max_height_ratio <= 0):
        return rejected("Cấu hình kích thước khuôn mặt không hợp lệ.")
    try:
        edge_margin_ratio = float(edge_margin_ratio)
    except (TypeError, ValueError):
        return rejected("Cấu hình khoảng cách mép khung không hợp lệ.")
    if not np.isfinite(edge_margin_ratio) or edge_margin_ratio < 0 or edge_margin_ratio >= 0.5:
        return rejected("Cấu hình khoảng cách mép khung không hợp lệ.")

    guide_height = min(height * 0.72, width * 0.86)
    guide_width = guide_height * 0.78
    guide_x, guide_y = width * 0.5, height * 0.51
    face_width, face_height = x2 - x1, y2 - y1
    if face_width < guide_width * 0.48 or face_height < guide_height * 0.5:
        return rejected("Mặt quá xa. Tiến gần camera hơn.")
    if (face_width > guide_width * max_width_ratio
            or face_height > guide_height * max_height_ratio):
        return rejected("Mặt quá gần. Lùi nhẹ để thấy toàn bộ khuôn mặt.")
    edge_x = face_width * edge_margin_ratio
    edge_y = face_height * edge_margin_ratio
    if (x1 < edge_x or y1 < edge_y
            or width - x2 < edge_x or height - y2 < edge_y):
        return rejected("Đưa khuôn mặt xa mép khung hình hơn.")
    if (abs((x1 + x2) / 2 - guide_x) / guide_width > tolerance_x
            or abs((y1 + y2) / 2 - guide_y) / guide_height > tolerance_y):
        return rejected("Đưa khuôn mặt về gần vùng trung tâm, giữ khoảng cách phù hợp.")

    crop = frame[int(y1):int(y2), int(x1):int(x2)]
    if not crop.size:
        return rejected("Chưa trích xuất được khuôn mặt rõ nét.")
    try:
        gray = cv2.cvtColor(cv2.resize(crop, (128, 160)), cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(gray.mean())
    except cv2.error:
        return rejected("Ảnh camera không hợp lệ.")
    is_esp32 = os.getenv("AI1_CAMERA_SOURCE", "webcam").strip().lower() in {"esp32", "esp32cam", "mjpeg"}
    min_brightness = 25 if is_esp32 else 40
    max_brightness = 240 if is_esp32 else 225
    min_sharpness = 12 if is_esp32 else 20
    if not np.isfinite(brightness) or brightness < min_brightness or brightness > max_brightness:
        return rejected("Ánh sáng chưa phù hợp. Chiếu sáng đều khuôn mặt.")
    if not np.isfinite(sharpness) or sharpness < min_sharpness:
        return rejected("Ảnh chưa rõ. Giữ yên và kiểm tra nét camera.")
    return {"ready": True, "instruction": "Đúng hướng, giữ yên.",
            "sharpness": sharpness, "brightness": brightness}


class FaceRecognitionEngine:
    """
    Wrapper InsightFace FaceAnalysis cho enrollment.

    Usage:
        engine = FaceRecognitionEngine()
        engine.initialize()
        vector_bytes, emb_np = engine.extract_embedding(frame)
    """

    def __init__(self):
        self._app = None
        self._recognition_model = None
        self._model_path = None
        self._initialized = False
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # initialize
    # ------------------------------------------------------------------

    def initialize(self):
        """Load the Buffalo SCRFD detector and the selected recognition ONNX.

        Fine-tuned mode reuses InsightFace's ArcFaceONNX adapter for the exact
        112x112 five-landmark alignment and 127.5/127.5 normalization. The
        original profile keeps the recognition graph shipped with buffalo_l.
        """
        global ACTIVE_MODEL_SHA256
        with self._lock:
            if self._initialized:
                return

            try:
                from insightface.app import FaceAnalysis
            except ImportError as exc:
                raise RuntimeError(
                    f"insightface is not installed; install the clone dependencies. Details: {exc}"
                ) from exc

            model_path = PROJECT_ROOT / (
                FINETUNED_MODEL_RELATIVE_PATH if MODEL_PROFILE == "finetuned"
                else ORIGINAL_MODEL_RELATIVE_PATH
            )
            if not model_path.is_file():
                raise RuntimeError(f"Selected {MODEL_NAME} ONNX is missing: {model_path}")
            digest = hashlib.sha256()
            with model_path.open("rb") as model_file:
                for chunk in iter(lambda: model_file.read(1024 * 1024), b""):
                    digest.update(chunk)
            model_sha256 = digest.hexdigest()
            if model_sha256 != EXPECTED_MODEL_SHA256[MODEL_PROFILE]:
                raise RuntimeError(
                    f"Selected {MODEL_NAME} SHA-256 mismatch: {model_sha256}"
                )

            try:
                allowed_modules = ["detection"] if MODEL_PROFILE == "finetuned" else ["detection", "recognition"]
                self._app = FaceAnalysis(
                    name=MODEL_PACK_NAME,
                    root=str(PROJECT_ROOT),
                    allowed_modules=allowed_modules,
                    providers=["CPUExecutionProvider"],
                )
                self._app.prepare(ctx_id=-1, det_size=(640, 640))

                if MODEL_PROFILE == "finetuned":
                    from insightface.model_zoo import get_model
                    recognition_model = get_model(
                        str(model_path), providers=["CPUExecutionProvider"]
                    )
                    if recognition_model is None:
                        raise RuntimeError("InsightFace could not load the fine-tuned recognition ONNX.")
                    recognition_model.prepare(ctx_id=-1)
                    input_size = tuple(getattr(recognition_model, "input_size", ()))
                    if input_size != (112, 112):
                        raise RuntimeError(
                            f"Fine-tuned recognition input must be 112x112; received {input_size}."
                        )
                    self._app.models["recognition"] = recognition_model
                    self._recognition_model = recognition_model
                else:
                    self._recognition_model = self._app.models.get("recognition")
                    if self._recognition_model is None:
                        raise RuntimeError("Buffalo-L original recognition model did not load.")

                self._model_path = model_path
                ACTIVE_MODEL_SHA256 = model_sha256
                self._initialized = True
                logging.getLogger("ai1.model").info("Fine-tuned model and face detector are ready.")
            except Exception as exc:
                self._app = None
                self._recognition_model = None
                self._model_path = None
                raise RuntimeError(f"[face_engine] Failed to initialize {MODEL_NAME}: {exc}") from exc

    # ------------------------------------------------------------------
    # extract_embedding
    # ------------------------------------------------------------------

    def detect_embeddings(self, frame, detection_threshold=None):
        """
        Detect faces and extract one normalized 512D embedding per detected face.

        Args:
            frame: OpenCV BGR image.
            detection_threshold: Optional SCRFD candidate threshold. The
                enrollment path uses a lower floor to count weak secondary
                detections; the enrollment quality gate still requires 0.65.

        Returns:
            list[dict]: Embedding bytes/array, bounding box, detector score, and pose.
        """
        if not self._initialized or self._app is None:
            raise RuntimeError("Engine chua duoc khoi tao. Goi initialize() truoc.")
        if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0:
            raise RuntimeError("Frame BGR dau vao khong hop le.")
        try:
            minimum_score = DETECTION_MIN_SCORE if detection_threshold is None else float(detection_threshold)
        except (TypeError, ValueError) as exc:
            raise ValueError("Detection threshold must be between 0 and 1.") from exc
        if not np.isfinite(minimum_score) or minimum_score < 0.0 or minimum_score > 1.0:
            raise ValueError("Detection threshold must be between 0 and 1.")

        with self._lock:
            detector = getattr(self._app, "det_model", None)
            original_threshold = getattr(detector, "det_thresh", None)
            lower_threshold = minimum_score < DETECTION_MIN_SCORE
            if lower_threshold and (detector is None or original_threshold is None):
                raise RuntimeError("SCRFD does not expose a configurable detection threshold.")
            try:
                if lower_threshold:
                    detector.det_thresh = minimum_score
                faces = self._app.get(frame)
            finally:
                if lower_threshold:
                    detector.det_thresh = original_threshold

        results = []
        for face in faces:
            try:
                score = float(getattr(face, "det_score", 0.0))
            except (TypeError, ValueError):
                continue
            bbox = getattr(face, "bbox", None)
            if not np.isfinite(score) or score < minimum_score or score > 1.0:
                continue
            if bbox is None:
                continue
            try:
                bbox = np.asarray(bbox, dtype=np.float64).reshape(-1)
            except (TypeError, ValueError):
                continue
            if bbox.size != 4 or not np.all(np.isfinite(bbox)) or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                continue
            raw_emb = getattr(face, "normed_embedding", None)
            if raw_emb is None:
                raw_emb = getattr(face, "embedding", None)
            if raw_emb is None:
                raise RuntimeError("Model khong tra ve embedding (thieu recognition module?)")

            embedding = np.asarray(raw_emb, dtype=np.float32).reshape(-1)
            if embedding.size != EMBEDDING_DIMENSIONS:
                raise RuntimeError(
                    f"Embedding khong hop le: kich thuoc {embedding.size}, can {EMBEDDING_DIMENSIONS}."
                )
            norm = float(np.linalg.norm(embedding))
            if not np.isfinite(norm) or norm <= 1e-12:
                raise RuntimeError("Embedding khong hop le: norm bang 0 hoac khong huu han.")
            embedding = np.asarray(embedding / norm, dtype=np.float32)

            keypoints = getattr(face, "kps", None)
            pose = None
            keypoint_payload = None
            if keypoints is not None:
                try:
                    pose = estimate_head_pose(keypoints, frame.shape)
                    keypoint_payload = np.asarray(
                        keypoints, dtype=np.float64
                    ).reshape(5, 2).tolist()
                except (ValueError, cv2.error):
                    pose = None
            results.append({
                "embedding": embedding,
                "vector_bytes": embedding.astype("<f4", copy=False).tobytes(),
                "bbox": [float(value) for value in bbox],
                "detection_score": score,
                # InsightFace SCRFD landmarks are the two eye centers, nose
                # tip, and two mouth corners. They are for head-pose geometry,
                # never pupil/gaze classification.
                "keypoints": keypoint_payload,
                "head_pose": pose,
            })
        return results

    def detect_enrollment_embeddings(self, frame):
        """Count lower-confidence SCRFD candidates for enrollment only."""
        return self.detect_embeddings(frame, detection_threshold=ENROLLMENT_DETECTION_FLOOR)

    def detect_pose_faces(self, frame, detection_threshold=ENROLLMENT_DETECTION_FLOOR):
        """Run SCRFD and solvePnP without invoking ArcFace recognition.

        AUTO enrollment calls this for its per-frame pose/quality tracking. The
        same detector instance and engine lock are used as ``detect_embeddings``;
        ArcFace is reserved for the selected best frame. The temporary detector
        threshold (needed by older InsightFace versions) is always restored.
        """
        if not self._initialized or self._app is None:
            raise RuntimeError("Engine chua duoc khoi tao. Goi initialize() truoc.")
        if (not isinstance(frame, np.ndarray) or frame.ndim != 3
                or frame.shape[2] != 3 or frame.size == 0):
            raise RuntimeError("Frame BGR dau vao khong hop le.")
        try:
            minimum_score = float(detection_threshold)
        except (TypeError, ValueError) as exc:
            raise ValueError("Detection threshold must be between 0 and 1.") from exc
        if not np.isfinite(minimum_score) or not 0.0 <= minimum_score <= 1.0:
            raise ValueError("Detection threshold must be between 0 and 1.")

        with self._lock:
            detector = getattr(self._app, "det_model", None)
            detect = getattr(detector, "detect", None)
            if not callable(detect):
                raise RuntimeError("InsightFace SCRFD detector is unavailable.")
            original_threshold = getattr(detector, "det_thresh", None)
            lower_threshold = minimum_score < DETECTION_MIN_SCORE
            supports_det_thresh = False
            try:
                supports_det_thresh = "det_thresh" in inspect.signature(detect).parameters
            except (TypeError, ValueError):
                pass
            if lower_threshold and not supports_det_thresh and original_threshold is None:
                raise RuntimeError("SCRFD does not expose a configurable detection threshold.")
            try:
                if lower_threshold and not supports_det_thresh:
                    detector.det_thresh = minimum_score
                kwargs = {"max_num": 0, "metric": "default"}
                if supports_det_thresh:
                    kwargs["det_thresh"] = minimum_score
                bboxes, keypoints = detect(frame, **kwargs)
            finally:
                if lower_threshold and not supports_det_thresh:
                    detector.det_thresh = original_threshold

        if bboxes is None:
            return []
        try:
            boxes = np.asarray(bboxes, dtype=np.float64)
            points = None if keypoints is None else np.asarray(keypoints, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("SCRFD returned malformed detections.") from exc
        if boxes.size == 0:
            return []
        if boxes.ndim != 2 or boxes.shape[1] < 5:
            raise RuntimeError("SCRFD returned malformed bounding boxes.")
        if points is not None and (points.ndim != 3 or points.shape[1:] != (5, 2)):
            points = None

        results = []
        for index, row in enumerate(boxes):
            score = float(row[4])
            bbox = row[:4]
            if (not np.isfinite(score) or score < minimum_score or score > 1.0
                    or not np.all(np.isfinite(bbox)) or bbox[2] <= bbox[0]
                    or bbox[3] <= bbox[1]):
                continue
            keypoint_payload = None
            pose = None
            if points is not None and index < len(points) and np.all(np.isfinite(points[index])):
                keypoint_payload = points[index].tolist()
                try:
                    pose = estimate_head_pose(points[index], frame.shape)
                except (ValueError, cv2.error):
                    pose = None
            results.append({
                "bbox": [float(value) for value in bbox],
                "detection_score": score,
                "keypoints": keypoint_payload,
                "head_pose": pose,
            })
        return results

    def inspect_pose(self, frame):
        """
        Inspect face count and head pose without writing an embedding to storage.

        Args:
            frame: OpenCV BGR image.

        Returns:
            dict: Face count, coarse pose label, and yaw/pitch when available.
        """
        faces = self.detect_embeddings(frame)
        if not faces:
            return {"face_count": 0, "current_pose": "no_face", "yaw": None, "pitch": None}
        if len(faces) != 1:
            return {"face_count": len(faces), "current_pose": "multiple_faces", "yaw": None, "pitch": None}
        pose = faces[0]["head_pose"]
        quality = assess_capture_quality(frame, faces[0])
        if pose is None:
            return {"face_count": 1, "current_pose": "unknown", "yaw": None, "pitch": None,
                    "quality_ok": quality["ready"], "quality_instruction": quality["instruction"]}
        return {"face_count": 1, "current_pose": classify_head_pose(pose["yaw"], pose["pitch"]), **pose,
                "quality_ok": quality["ready"], "quality_instruction": quality["instruction"]}

    def extract_embedding(self, frame):
        """
        Phân tích frame và trích xuất embedding khuôn mặt đã chuẩn hóa 512 chiều.

        Tham so:
            frame: numpy ndarray BGR do OpenCV cung cấp.

        Tra ve:
            tuple: (vector_bytes, embedding_np), lần lượt là 2048 byte float32
                little-endian và mảng numpy shape (512,), dtype float32.

        Raises:
            RuntimeError("Chua khoi tao engine")
            RuntimeError("Khong phat hien khuon mat")
            RuntimeError("Chi duoc co mot khuon mat")
            RuntimeError("Embedding khong hop le: ...")
        """
        faces = self.detect_embeddings(frame)

        if len(faces) == 0:
            raise RuntimeError("Khong phat hien khuon mat")

        if len(faces) > 1:
            raise RuntimeError("Chi duoc co mot khuon mat")

        return faces[0]["vector_bytes"], faces[0]["embedding"]


# ============================================================
# Singleton — khoi tao lazy khi can
# ============================================================

face_engine = FaceRecognitionEngine()
