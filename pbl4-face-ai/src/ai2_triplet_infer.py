"""Infer from three already captured images, without opening a camera."""

import argparse
import base64
import json
import math
from pathlib import Path
import sys

import cv2
import joblib
import numpy as np

from .ai2_temporal_training import RUN_DIR
from .ai2_triplet import FEATURE_NAMES, SCHEMA, TripletExtractor, predict_triplet
from .ai2_triplet_data import read_three

MAX_REQUEST = 9_000_000


def load_model(path):
    bundle = joblib.load(path)
    if bundle["schema"] != SCHEMA or tuple(bundle["feature_names"]) != FEATURE_NAMES:
        raise ValueError("Model does not use the three-snapshot feature contract")
    return bundle


def read_image(path):
    try:
        return cv2.imdecode(np.frombuffer(Path(path).read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        return None


def decode_triplet(payload):
    values = json.loads(payload)
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("Expected exactly three JPEGs")
    return [cv2.imdecode(np.frombuffer(base64.b64decode(value, validate=True), dtype=np.uint8),
                         cv2.IMREAD_COLOR) for value in values]


def serve(bundle, extractor):
    # One response per request. Only a local parent process supplies these lines.
    for line in iter(lambda: sys.stdin.buffer.readline(MAX_REQUEST + 1), b""):
        if len(line) > MAX_REQUEST:
            break
        try:
            result = predict_triplet(bundle, extractor, decode_triplet(line))
        except (TypeError, ValueError, cv2.error):
            result = {"label": "Unknown", "reason": "INVALID_INPUT", "fatigue_score": None}
        print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=RUN_DIR / "three-snapshot" / "model.joblib")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdio", action="store_true")
    mode.add_argument("--video", type=Path, help="Read three snapshots from a local video for replay")
    parser.add_argument("--start-seconds", type=float, default=60)
    parser.add_argument("images", nargs="*")
    args = parser.parse_args()
    if (args.images and (args.stdio or args.video)) or (not args.stdio and not args.video and len(args.images) != 3):
        parser.error("Supply three chronological image paths, --video, or --stdio")
    if not math.isfinite(args.start_seconds) or args.start_seconds < 0:
        parser.error("--start-seconds must be nonnegative and finite")
    bundle = load_model(args.model)
    with TripletExtractor() as extractor:
        if args.stdio:
            serve(bundle, extractor)
        else:
            frames = read_three(args.video, args.start_seconds) if args.video else [read_image(path) for path in args.images]
            print(json.dumps(predict_triplet(bundle, extractor, frames)))


if __name__ == "__main__":
    main()
