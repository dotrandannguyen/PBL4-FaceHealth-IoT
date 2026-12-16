import argparse
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

TRAIN = Path(r"C:\PBL4_ArcFace_Training")
sys.path.insert(0, str(TRAIN))
_original_imread = cv2.imread

def _unicode_safe_imread(path, flags=cv2.IMREAD_COLOR):
    value = os.fspath(path)
    if os.name == "nt" and any(ord(char) > 127 for char in value):
        try:
            encoded = np.fromfile(value, dtype=np.uint8)
            if encoded.size == 0:
                return None
            return cv2.imdecode(encoded, flags)
        except (OSError, ValueError):
            return None
    return _original_imread(path, flags)

cv2.imread = _unicode_safe_imread
from src.data.preprocess import align_dataset

parser = argparse.ArgumentParser()
parser.add_argument("--raw", required=True)
parser.add_argument("--processed", required=True)
parser.add_argument("--detector", required=True)
parser.add_argument("--manifest", required=True)
args = parser.parse_args()
result = align_dataset(args.raw, args.processed, args.detector, args.manifest,
    cpu_threads=2, resume=False, progress_every=500, detector_size=640, det_threshold=0.5)
summary = {key: result[key] for key in ("raw_root", "processed_root", "input_count", "processed_count", "skipped_count", "detector_path", "detector_input_size", "detector_threshold")}
print(json.dumps(summary, ensure_ascii=False, indent=2))
