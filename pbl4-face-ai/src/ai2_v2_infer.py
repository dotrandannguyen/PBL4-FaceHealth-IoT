"""Standalone AI2 v2 inference for three chronological snapshots (CLI, video, or --stdio)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time

import joblib
import numpy as np

from .ai2_triplet_data import read_three
from .ai2_triplet_infer import decode_triplet, read_image
from .ai2_v2_features import AI2V2Extractor, DEFAULT_ONNX_PATH, SCHEMA_V2, V2_RUN_DIR, summarize_triplet_v2

DEFAULT_CONFIG_PATH = V2_RUN_DIR / "config_v2.json"
MAX_REQUEST = 9_000_000


def extractor_options(bundle, min_sharpness=None):
    use_onnx = bundle["policy"] in ("onnx_only", "hybrid_frame_logreg")
    default_sharpness = 12.0 if bundle.get("camera_source") == "esp32" else 20.0
    return dict(use_onnx=use_onnx, onnx_path=bundle.get("onnx_path", DEFAULT_ONNX_PATH),
                min_sharpness=float(min_sharpness if min_sharpness is not None
                                    else bundle.get("min_sharpness", default_sharpness)),
                intra_threads=bundle.get("intra_threads", 2 if use_onnx else None),
                quality_profile=bundle.get("quality_profile", "legacy"))


def load_v2_bundle(config_path: Path | str = DEFAULT_CONFIG_PATH) -> dict:
    config_file = Path(config_path)
    cfg = json.loads(config_file.read_text(encoding="utf-8"))
    if cfg.get("schema") != SCHEMA_V2:
        raise ValueError("Config does not use the AI2 v2 schema")
    bundle = dict(cfg)
    model_rel = cfg.get("model_file")
    if model_rel:
        model_path = Path(model_rel)
        if not model_path.is_absolute():
            model_path = config_file.parent / model_path
        bundle["sklearn_model"] = joblib.load(model_path)
    onnx_rel = cfg.get("onnx_file")
    if onnx_rel:
        onnx_path = Path(onnx_rel)
        if not onnx_path.is_absolute():
            onnx_path = config_file.parent / onnx_path
        bundle["onnx_path"] = onnx_path
    return bundle


def hybrid_frame_features(obs: dict) -> list[float]:
    return [
        float(obs["p_onnx"] if obs["p_onnx"] is not None else 0.0),
        float(obs["blink_min"]),
        float(obs["blink_mean"]),
        float(obs["squint_mean"]),
        float(obs["jaw_open"]),
        float(obs["brow_down"]),
        float(obs["mouth_frown"]),
        float(obs["ear_mean"]),
        float(obs["pitch"]),
    ]


def score_observations(bundle: dict, observations: list[dict]) -> tuple[list[float], float]:
    """Compute per-frame scores and an aggregated triplet score (dt-invariant)."""
    policy = bundle["policy"]
    if policy == "onnx_only":
        frame_scores = [float(obs["p_onnx"]) for obs in observations]
        sorted_scores = sorted(frame_scores)
        # Second-highest score directly controls >= 2/3 voting threshold.
        aggregation = bundle.get("aggregation", "median")
        if aggregation == "median":
            triplet_score = sorted_scores[1]
        elif aggregation == "median_lower":
            triplet_score = .75 * sorted_scores[1] + .25 * sorted_scores[0]
        else:
            raise ValueError(f"Unsupported aggregation: {aggregation}")
        return frame_scores, triplet_score

    if policy == "hybrid_frame_logreg":
        model = bundle["sklearn_model"]
        idx = list(model.classes_).index("Fatigue")
        x = np.array([hybrid_frame_features(obs) for obs in observations], dtype=np.float64)
        frame_scores = [float(p) for p in model.predict_proba(x)[:, idx]]
        triplet_score = float(sorted(frame_scores)[1])
        return frame_scores, triplet_score

    if policy in ("blendshapes_rf", "blendshapes_logreg"):
        model = bundle["sklearn_model"]
        idx = list(model.classes_).index("Fatigue")
        vec = summarize_triplet_v2(observations)
        triplet_score = float(model.predict_proba(vec.reshape(1, -1))[0, idx])
        frame_scores = [
            float(obs["p_onnx"]) if obs.get("p_onnx") is not None else float(obs["blink_min"])
            for obs in observations
        ]
        return frame_scores, triplet_score

    raise ValueError(f"Unsupported AI2 v2 policy: {policy}")


def decide_triplet_v2(bundle: dict, observations: list[dict]) -> dict:
    """Apply cautious Normal-first decision policy on 3 valid observations."""
    frame_scores, triplet_score = score_observations(bundle, observations)
    th = float(bundle["threshold"])
    normal_below = float(bundle.get("normal_below", th))
    min_flagged = int(bundle.get("min_flagged_frames", 2))
    policy = bundle["policy"]

    eye_closed_frames = sum(1 for obs in observations if obs["blink_min"] >= 0.55)
    yawn_frames = sum(1 for obs in observations if obs["jaw_open"] >= 0.50 and obs["squint_mean"] >= 0.20)
    backlit_frames = sum(1 for obs in observations if obs.get("backlit_restored"))
    flagged_frames = sum(1 for s in frame_scores if s >= th)
    cue_fatigue = bool(bundle.get("use_cue_gate", False)) and (eye_closed_frames >= 2 or yawn_frames >= 2)

    if policy in ("onnx_only", "hybrid_frame_logreg"):
        if (flagged_frames >= min_flagged and triplet_score >= th) or cue_fatigue:
            label = "Fatigue"
            reason = None
        elif triplet_score < normal_below:
            label = "Normal"
            reason = None
        else:
            label = "Unknown"
            reason = "LOW_OR_INCONSISTENT_EVIDENCE"
    else:
        if triplet_score >= th or cue_fatigue:
            label = "Fatigue"
            reason = None
        elif triplet_score < normal_below:
            label = "Normal"
            reason = None
        else:
            label = "Unknown"
            reason = "LOW_OR_INCONSISTENT_EVIDENCE"

    return {
        "label": label,
        "reason": reason,
        "fatigue_score": round(float(triplet_score), 4),
        "frame_scores": [round(float(s), 4) for s in frame_scores],
        "cues": {
            "eye_closed_frames": int(eye_closed_frames),
            "yawn_frames": int(yawn_frames),
            "flagged_frames": int(flagged_frames),
            "backlit_frames": int(backlit_frames),
        },
    }


def predict_triplet_v2(bundle: dict, extractor: AI2V2Extractor, frames: list) -> dict:
    started = time.perf_counter()
    observations, reason = extractor.extract_triplet(frames)
    if observations is None:
        return {
            "label": "Unknown",
            "reason": reason,
            "fatigue_score": None,
            "frame_scores": None,
            "cues": None,
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }
    res = decide_triplet_v2(bundle, observations)
    res["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    return res


def serve(bundle: dict, extractor: AI2V2Extractor) -> None:
    for line in iter(lambda: sys.stdin.buffer.readline(MAX_REQUEST + 1), b""):
        if len(line) > MAX_REQUEST:
            break
        try:
            frames = decode_triplet(line)
            result = predict_triplet_v2(bundle, extractor, frames)
        except Exception:
            result = {
                "label": "Unknown",
                "reason": "INVALID_INPUT",
                "fatigue_score": None,
                "frame_scores": None,
                "cues": None,
                "latency_ms": 0.0,
            }
        print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--min-sharpness", type=float, default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdio", action="store_true")
    mode.add_argument("--video", type=Path, help="Read three snapshots from a local video")
    parser.add_argument("--start-seconds", type=float, default=60.0)
    parser.add_argument("images", nargs="*")
    args = parser.parse_args()
    if (args.images and (args.stdio or args.video)) or (not args.stdio and not args.video and len(args.images) != 3):
        parser.error("Supply three chronological image paths, --video, or --stdio")
    if not math.isfinite(args.start_seconds) or args.start_seconds < 0:
        parser.error("--start-seconds must be nonnegative and finite")

    bundle = load_v2_bundle(args.model)
    with AI2V2Extractor(**extractor_options(bundle, args.min_sharpness)) as extractor:
        if args.stdio:
            serve(bundle, extractor)
        else:
            frames = read_three(args.video, args.start_seconds) if args.video else [read_image(p) for p in args.images]
            print(json.dumps(predict_triplet_v2(bundle, extractor, frames), ensure_ascii=False))


if __name__ == "__main__":
    main()
