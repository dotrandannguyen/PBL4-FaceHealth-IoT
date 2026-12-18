"""Resumable extraction of sparse, chronological three-frame samples."""

from concurrent.futures import ThreadPoolExecutor
import json
import math

import cv2
import numpy as np

from .ai2_temporal_training import open_video
from .ai2_triplet import INTERVAL, SCHEMA, TripletExtractor
from .atomic_storage import atomic_write

SAMPLES = 24
SPAN = 80


def sample_plan(fps, length, cached_start):
    step = max(1, math.ceil(INTERVAL * fps - 1e-6))
    first = min(round(cached_start * fps), max(0, length - round(30 * fps)))
    last = min(length - 1 - 2 * step, first + round(SPAN * fps) - 2 * step)
    if last < first:
        return {}
    starts = np.linspace(first, last, SAMPLES, dtype=int)
    # Keep samples non-overlapping even on unusually short source clips.
    chosen = []
    for start in starts:
        if not chosen or start > chosen[-1] + 2 * step:
            chosen.append(int(start))
    return {start + i * step: (start, i) for start in chosen for i in range(3)}


def read_three(path, start_seconds):
    capture, fps = open_video(path)
    try:
        plan = sample_plan(fps, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)), start_seconds)
        frames = []
        for index in sorted(plan)[:3]:
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = capture.read()
            if not ok:
                return []
            frames.append(frame)
        return frames
    finally:
        capture.release()


def extract_video(path, label, checkpoints, prior_cache):
    subject = path.parent.name
    video_id = f"{subject}/{path.name}"
    key = f"{subject}_{label}.json"
    checkpoint = checkpoints / key
    stat = path.stat()
    prior = prior_cache / f"{subject}_{path.stem}.npz"
    start = 60
    if prior.is_file():
        with np.load(prior, allow_pickle=False) as data:
            start = int(data["start"])
    fingerprint = [SCHEMA, video_id, stat.st_size, stat.st_mtime_ns, start, SAMPLES, SPAN]
    if checkpoint.is_file():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if saved["fingerprint"] == fingerprint:
            return saved["rows"]
    cap, fps = open_video(path)
    try:
        plan = sample_plan(fps, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), start)
        if not plan:
            raise ValueError(f"Video too short for three snapshots: {video_id}")
        batches = {anchor: [None, None, None] for anchor, _ in plan.values()}
        first = min(plan)
        if first and not cap.set(cv2.CAP_PROP_POS_FRAMES, first):
            raise OSError(f"Cannot seek {video_id}")
        with TripletExtractor() as extractor:
            for index in range(first, max(plan) + 1):
                if not cap.grab():
                    break
                if index in plan:
                    anchor, position = plan[index]
                    ok, frame = cap.retrieve()
                    batches[anchor][position] = extractor.observe(frame) if ok else None
        from .ai2_triplet import summarize_triplet
        rows = []
        spacing = max(1, math.ceil(INTERVAL * fps - 1e-6)) / fps
        for anchor, observations in batches.items():
            reason = next((item[1] if item is not None else "VIDEO_FRAME_UNAVAILABLE"
                           for item in observations if item is None or item[0] is None), None)
            features = summarize_triplet([item[0] for item in observations]) if reason is None else None
            rows.append(dict(subject_id=subject, session_id=video_id, video_id=video_id, label=label,
                             label_source="self_reported_uta_video", start_seconds=anchor / fps,
                             spacing_seconds=spacing, rejection=reason,
                             features=features.tolist() if features is not None else None))
        atomic_write(checkpoint, json.dumps({"fingerprint": fingerprint, "rows": rows}).encode())
        print(f"{video_id}: {sum(row['features'] is not None for row in rows)}/{len(rows)} valid", flush=True)
        return rows
    finally:
        cap.release()


def extract_dataset(videos, checkpoints, prior_cache, workers):
    cv2.setNumThreads(1)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return [row for rows in executor.map(
            lambda item: extract_video(item[1], item[0][1], checkpoints, prior_cache),
            sorted(videos.items())) for row in rows]
