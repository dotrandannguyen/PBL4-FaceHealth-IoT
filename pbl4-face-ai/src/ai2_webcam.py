"""Run the standalone two-class AI2 on a USB webcam or local test video."""

import argparse
from collections import deque
import math
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from .ai2_temporal import TemporalPipeline, WindowSettings
from .ai2_features_v2 import FEATURE_NAMES as V2_FEATURES, SCHEMA as V2_SCHEMA, TemporalPipelineV2
from .ai2_temporal_training import RUN_DIR, load_model, open_video, video_frames


TITLE = "PBL4 AI2 - Webcam"


def open_webcam(index):
    backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF) if sys.platform == "win32" else (cv2.CAP_ANY,)
    for backend in backends:
        camera = cv2.VideoCapture(index, backend)
        if camera.isOpened():
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            return camera
        camera.release()
    raise OSError(f"Cannot open webcam {index}")


def webcam_frames(camera):
    last_frame = time.monotonic()
    while True:
        ok, frame = camera.read()
        timestamp = time.monotonic()
        if ok and frame is not None:
            last_frame = timestamp
            yield frame, timestamp
        elif timestamp - last_frame > 3:
            raise OSError("Webcam stopped producing frames for 3 seconds")
        else:
            yield None, timestamp
            time.sleep(0.02)


def draw_status(frame, status, subtitle, fraction, color):
    if frame.shape[1] > 900:
        height = round(900 * frame.shape[0] / frame.shape[1])
        frame = cv2.resize(frame, (900, height), interpolation=cv2.INTER_AREA)
    preview = frame.copy()
    height, width = preview.shape[:2]
    cv2.rectangle(preview, (0, 0), (width, min(84, height)), (24, 25, 30), -1)
    cv2.putText(preview, status, (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2, cv2.LINE_AA)
    cv2.putText(preview, subtitle, (16, 63), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (222, 222, 228), 1, cv2.LINE_AA)
    cv2.rectangle(preview, (0, 80), (int(width * fraction), 83), color, -1)
    return preview


def run(model_path, camera_index, video=None, duration=None, start_seconds=0, headless=False):
    cv2.setNumThreads(1)
    import joblib
    bundle = joblib.load(model_path)
    upgraded = bundle.get("schema") == V2_SCHEMA
    if upgraded:
        model = bundle["model"]
        settings = WindowSettings(**bundle["window"])
        if tuple(bundle["feature_names"]) != V2_FEATURES or model.n_features_in_ != len(V2_FEATURES):
            raise ValueError("Model and webcam feature schemas differ")
    else:
        model, settings = load_model(model_path)
    pipeline_type = TemporalPipelineV2 if upgraded else TemporalPipeline
    history = deque(maxlen=3 if upgraded else 1)
    min_display_score = 0.65 if upgraded else 0.0
    if video:
        capture, fps = open_video(video)
        first = round(start_seconds * fps)
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        frames = video_frames(capture, fps, first, count)
        source = "video"
    else:
        capture = open_webcam(camera_index)
        frames = webcam_frames(capture)
        source = f"webcam {camera_index} ({capture.getBackendName()})"
    print(f"Opened {source}; {settings.seconds}s window at {settings.fps} samples/s", flush=True)

    wall_start = time.perf_counter()
    first_timestamp = None
    frames_seen, evaluated, predictions = 0, 0, 0
    label, confidence = None, 0
    try:
        if not headless:
            cv2.namedWindow(TITLE, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(TITLE, 800, 600)
        with pipeline_type(settings, hop_seconds=1) as pipeline:
            for frame, timestamp in frames:
                if first_timestamp is None:
                    first_timestamp = timestamp
                if duration is not None and timestamp - first_timestamp >= duration:
                    break
                if frame is not None:
                    frames_seen += 1
                result = pipeline.feed(frame, timestamp)
                if pipeline.last_observation is None:
                    label = None
                    confidence = 0
                    history.clear()
                if result is not None:
                    evaluated += 1
                    window_end = result.end if video else result.end - first_timestamp
                    if result.features is None or pipeline.last_observation is None:
                        label = None
                        confidence = 0
                        history.clear()
                        print(f"Window {window_end:.2f}s: no result, coverage {result.coverage:.0%}", flush=True)
                    else:
                        history.append(model.predict_proba([result.features])[0])
                        probabilities = np.mean(history, axis=0)
                        best = int(np.argmax(probabilities))
                        confidence = float(probabilities[best])
                        label = str(model.classes_[best]) if confidence >= min_display_score else None
                        predictions += int(label is not None)
                        outcome = label or "Unknown (low model score)"
                        print(f"Window {window_end:.2f}s: {outcome} {confidence:.1%}, coverage {result.coverage:.0%}", flush=True)
                if headless:
                    continue
                if frame is not None:
                    fraction = pipeline.ready_fraction()
                    status, color = "Chua danh gia", (210, 211, 255)
                    subtitle = "Giu mat trong khung hinh   |   Q / ESC: thoat"
                    if pipeline.last_observation is None:
                        subtitle = "Can thay ro mot khuon mat   |   Q / ESC: thoat"
                    elif fraction < 1:
                        subtitle = f"Dang thu du lieu {fraction:.0%}   |   Q / ESC: thoat"
                    elif label:
                        color = (90, 225, 135) if label == "Normal" else (60, 185, 255)
                        status = "Binh thuong" if label == "Normal" else "Met moi"
                        subtitle = f"Random Forest: {confidence:.0%}   |   Q / ESC: thoat"
                    elif confidence:
                        subtitle = f"Diem model thap: {confidence:.0%}   |   Q / ESC: thoat"
                    cv2.imshow(TITLE, draw_status(frame, status, subtitle, fraction, color))
                if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                    break
                if frames_seen and cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) < 1:
                    break
    finally:
        capture.release()
        if not headless:
            cv2.destroyAllWindows()
    if not frames_seen:
        raise OSError(f"No frames read from {source}")
    print(f"Released {source}; frames={frames_seen}, sampled={pipeline.sampled_frames}, "
          f"valid_face_samples={pipeline.valid_frames}, windows={evaluated}, "
          f"predictions={predictions}, wall_seconds={time.perf_counter() - wall_start:.2f}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=RUN_DIR / "model.joblib")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--video", type=Path, help="Replay a local MP4 for an end-to-end check")
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--start-seconds", type=float, default=0)
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0):
        parser.error("--seconds must be positive")
    if args.headless and not args.video and args.seconds is None:
        parser.error("A headless webcam check requires --seconds")
    if not math.isfinite(args.start_seconds) or args.start_seconds < 0:
        parser.error("--start-seconds must be nonnegative")
    try:
        run(args.model, args.camera, args.video, args.seconds, args.start_seconds, args.headless)
    except (OSError, ValueError, cv2.error) as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
