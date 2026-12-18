"""Cache sampled Face Mesh measurements once per original clip."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import math
from pathlib import Path

import cv2
import numpy as np

from .ai2_features_v2 import SCHEMA, TemporalPipelineV2
from .ai2_temporal import WindowSettings
from .ai2_temporal_training import open_video, video_frames
from .atomic_storage import atomic_write


FPS = 12
START = 60
SECONDS = 120


def cache_video(path, root):
    key = f"{path.parent.name}_{path.stem}"
    target = root / f"{key}.npz"
    stat = path.stat()
    fingerprint = json.dumps([SCHEMA, path.name, stat.st_size, stat.st_mtime_ns, FPS, START, SECONDS])
    if target.is_file():
        try:
            with np.load(target, allow_pickle=False) as cached:
                if cached["fingerprint"].item() == fingerprint:
                    return target
        except (OSError, ValueError, KeyError):
            pass
    capture, fps = open_video(path)
    try:
        total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total_frames / fps
        start = min(START, max(0, math.floor(duration - 30)))
        first, last = round(start * fps), min(total_frames, round((start + SECONDS) * fps))
        slots = []
        with TemporalPipelineV2(WindowSettings(30, FPS)) as pipeline:
            # Record the pipeline's clock slots before calculating any window aggregates.
            pipeline.next_result = math.inf
            for frame, timestamp in video_frames(capture, fps, first, last):
                pipeline.feed(frame, timestamp)
                if pipeline.last_slot >= len(slots):
                    slots.extend([(np.nan,) * 5] * (pipeline.last_slot - len(slots)))
                    slots.append(pipeline.last_observation or (np.nan,) * 5)
        expected = (last - first) * FPS / fps
        if not slots or len(slots) < expected * 0.9:
            raise OSError(f"Incomplete decode: {path}")
        buffer = io.BytesIO()
        np.savez_compressed(buffer, slots=np.asarray(slots, dtype=np.float64),
                            fingerprint=fingerprint, start=start)
        atomic_write(target, buffer.getvalue())
        print(f"Cached {key}: {len(slots)} slots", flush=True)
        return target
    finally:
        capture.release()


def cache_videos(paths, root, workers):
    cv2.setNumThreads(1)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return list(executor.map(lambda path: cache_video(path, root), paths))
