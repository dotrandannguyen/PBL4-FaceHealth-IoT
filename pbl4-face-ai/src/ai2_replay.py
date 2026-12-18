"""Exercise a frozen three-photo model with RGB replay and controlled input faults."""

import argparse
import base64
import json
from pathlib import Path
import time

import cv2
import numpy as np

from .ai2_temporal_training import RUN_DIR
from .ai2_triplet import TripletExtractor, predict_triplet
from .ai2_triplet_data import read_three
from .ai2_triplet_infer import decode_triplet, load_model
from .ai2_upgrade import save_json

ROOT = RUN_DIR / "triplet-retrain"


def replay(bundle, people):
    cases = []
    jpeg_timing = None
    with TripletExtractor() as extractor:
        def add_case(name, frames, provenance, video_label=None):
            start = time.perf_counter()
            result = predict_triplet(bundle, extractor, frames)
            cases.append(dict(case=name, provenance=provenance, video_label=video_label,
                              cpu_ms=(time.perf_counter() - start) * 1000, **result))

        for person in people:
            for file_label, video_label in (("0", "Normal"), ("10", "Fatigue")):
                video = next((p for p in (RUN_DIR / "videos" / person).glob(file_label + ".*")
                              if p.suffix.lower() in (".mp4", ".m4v", ".mov", ".avi")), None)
                if not video:
                    continue
                for anchor in (60, 90):
                    frames = read_three(video, anchor)
                    add_case(f"{person}/{video.name}@{anchor}", frames, "UTA-RLDD RGB replay", video_label)
                    if file_label == "0" and len(frames) == 3 and person == people[0] and anchor == 60:
                        jpeg_timing = benchmark_request(bundle, extractor, frames)
                        add_case("two_images", frames[:2], "simulated")
                        add_case("damaged_image", [None, *frames[1:]], "simulated")
                        add_case("no_face", [np.zeros_like(f) for f in frames], "simulated")
                        add_case("blur", [cv2.GaussianBlur(f, (61, 61), 14) for f in frames], "simulated")
                        add_case("low_light", [(f * .1).astype(np.uint8) for f in frames], "simulated")
                        add_case("overexposure", [cv2.convertScaleAbs(f, alpha=.5, beta=200) for f in frames], "simulated")
                        add_case("two_faces", [np.concatenate((f, f), axis=1) for f in frames], "simulated")
    return {"cases": cases, "jpeg_request_cpu_ms": jpeg_timing}


def benchmark_request(bundle, extractor, frames):
    payload = json.dumps([base64.b64encode(cv2.imencode(".jpg", frame)[1]).decode("ascii") for frame in frames])
    elapsed = []
    for _ in range(8):
        start = time.perf_counter()
        json.dumps(predict_triplet(bundle, extractor, decode_triplet(payload)))
        elapsed.append((time.perf_counter() - start) * 1000)
    return {"median": float(np.median(elapsed)), "p95": float(np.percentile(elapsed, 95)), "runs": len(elapsed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / "model.joblib")
    args = parser.parse_args()
    people = json.loads((ROOT / "metrics.json").read_text(encoding="utf-8"))["historical_people"]
    results = replay(load_model(args.model), people)
    save_json(ROOT / "replay.json", results)
    print(f"Saved {len(results['cases'])} replay and simulated-input cases.", flush=True)


if __name__ == "__main__":
    main()
