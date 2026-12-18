"""Audit the frozen MobileViT-v2 and compare limited triplet policies on separate people."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from .ai2_temporal_training import RUN_DIR, open_video
from .ai2_triplet_train import metrics
from .ai2_upgrade import save_json
from .ai2_v2_features import AI2V2Extractor, V2_RUN_DIR
from .ai2_v2_infer import decide_triplet_v2, load_v2_bundle

ROOT = V2_RUN_DIR / "triplet-quality-audit"
MANIFEST = V2_RUN_DIR / "finetuned/data/manifest.csv"
OLD_POLICY = dict(policy="onnx_only", threshold=.75, normal_below=.75, min_flagged_frames=2)
OBS_KEYS = ("p_onnx", "ear_mean", "yaw", "pitch", "roll", "blink_min", "jaw_open", "squint_mean",
            "native_sharpness", "backlit_restored")


def cache_video(extractor, rows, root):
    video = rows[0]["video_id"]
    path = root / (video.replace("/", "_") + ".json")
    source = RUN_DIR / "videos" / video
    stat = source.stat()
    fingerprint = [stat.st_size, stat.st_mtime_ns,
                   [[r["start_seconds"], r["spacing_seconds"], r["rejection"]] for r in rows]]
    if path.is_file():
        cache = json.loads(path.read_text(encoding="utf-8"))
        if cache["fingerprint"] == fingerprint:
            return cache["rows"]
    cap, fps = open_video(source)
    plan = defaultdict(list)
    batches = [[None] * 3 for _ in rows]
    rejected = [["VIDEO_FRAME_UNAVAILABLE"] * 3 for _ in rows]
    for i, row in enumerate(rows):
        anchor = round(row["start_seconds"] * fps)
        step = max(1, round(row["spacing_seconds"] * fps))
        for pos in range(3):
            plan[anchor + pos * step].append((i, pos))
    try:
        if min(plan) and not cap.set(cv2.CAP_PROP_POS_FRAMES, min(plan)):
            raise OSError(f"Cannot seek video {video}")
        for frame_id in range(min(plan), max(plan) + 1):
            if not cap.grab():
                break
            if frame_id in plan:
                ok, frame = cap.retrieve()
                obs, reason = extractor.observe(frame if ok else None, with_onnx=False)
                for i, pos in plan[frame_id]:
                    batches[i][pos] = obs.copy() if obs is not None else None
                    rejected[i][pos] = reason
    finally:
        cap.release()
    observed = [o for batch in batches for o in batch if o is not None]
    for start in range(0, len(observed), 9):
        group = observed[start:start + 9]
        for obs, score in zip(group, extractor.score_crops([o.pop("_crop") for o in group])):
            obs["p_onnx"] = score
    output = []
    for row, group, reasons in zip(rows, batches, rejected):
        output.append(dict(subject_id=row["subject_id"], video_id=video, label=row["label"],
                           start_seconds=row["start_seconds"], legacy_rejection=row["rejection"],
                           reasons=reasons, observations=[{k: o[k] for k in OBS_KEYS} if o else None for o in group]))
    save_json(path, dict(fingerprint=fingerprint, rows=output))
    print(f"Cached {video}", flush=True)
    return output


def eligible(row, profile):
    observations = row["observations"]
    if any(obs is None for obs in observations):
        return False
    if profile == "legacy":
        return row["legacy_rejection"] is None
    return all(obs["native_sharpness"] >= 20 for obs in observations)


def predictions(rows, profile, policy):
    return np.array([decide_triplet_v2(policy, r["observations"])["label"] if eligible(r, profile) else "Unknown"
                     for r in rows])


def measure(rows, profile, policy):
    predicted = predictions(rows, profile, policy)
    return metrics(np.array([r["label"] for r in rows]), predicted)


def pick_policy(rows):
    reference = measure(rows, "ai1_camera", OLD_POLICY)
    trials = []
    for aggregation, cues in (("median", False), ("median", True), ("median_lower", False)):
        for threshold in (.65, .75, .85):
            policy = dict(OLD_POLICY, aggregation=aggregation, use_cue_gate=cues,
                          threshold=threshold, normal_below=threshold)
            report = measure(rows, "ai1_camera", policy)
            passes = (report["unknown_rate"] <= reference["unknown_rate"]
                      and report["accuracy_all"] >= reference["accuracy_all"]
                      and report["false_positive_rate"] <= reference["false_positive_rate"]
                      and report["fatigue"]["recall"] >= reference["fatigue"]["recall"])
            trials.append(dict(policy=policy, validation=report, passes=passes))
    winner = max((trial for trial in trials if trial["passes"]),
                 key=lambda t: (t["validation"]["accuracy_all"], t["validation"]["macro_f1"]))
    return winner, trials


def diagnose(rows, output):
    pred = predictions(rows, "legacy", OLD_POLICY)
    neutral_reference = defaultdict(list)
    for row in rows:
        if row["label"] == "Normal" and eligible(row, "legacy"):
            neutral_reference[row["subject_id"]].append(float(np.median([o["ear_mean"] for o in row["observations"]])))

    def features(row):
        obs = row["observations"]
        yaw = max(abs(o["yaw"]) for o in obs)
        pitch = max(abs(o["pitch"]) for o in obs)
        ear = float(np.median([o["ear_mean"] for o in obs]))
        blink_count = sum(o["blink_min"] >= .55 for o in obs)
        values = neutral_reference[row["subject_id"]]
        neutral = float(np.median(values)) if values else None
        return dict(subject_id=row["subject_id"], video_id=row["video_id"], start_seconds=row["start_seconds"],
                    reference=row["label"], yaw_max_abs=yaw, pitch_max_abs=pitch, ear_median=ear,
                    alert_video_ear_reference=neutral, relative_ear=ear / neutral if neutral else None,
                    closed_frames=blink_count, yawn_cue_frames=sum(o["jaw_open"] >= .50 and o["squint_mean"] >= .20
                                                                   for o in obs),
                    mild_yaw=10 <= yaw <= 25, mild_pitch=10 <= pitch <= 25,
                    single_closed_frame=blink_count == 1, low_ear_proxy=ear < .19,
                    frame_scores=[o["p_onnx"] for o in obs])

    correct, errors = [], []
    for row, label in zip(rows, pred):
        if label == "Unknown":
            continue
        record = dict(features(row), prediction=label)
        (correct if row["label"] == label else errors).append(record)
    if errors:
        with output.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(errors[0]))
            writer.writeheader()
            writer.writerows(errors)
    flags = ("mild_yaw", "mild_pitch", "single_closed_frame", "low_ear_proxy")
    return {name: {"samples": len(group), "by_reference": Counter(r["reference"] for r in group),
                   **{k: sum(r[k] for r in group) for k in flags}}
            for name, group in (("accepted_errors", errors), ("accepted_correct", correct))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    frozen = load_v2_bundle(V2_RUN_DIR / "config_v2_ft.json")
    model_hash = hashlib.sha256(frozen["onnx_path"].read_bytes()).hexdigest()
    cache = json.loads((V2_RUN_DIR / "uta_codex_cache.json").read_text(encoding="utf-8"))
    with MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        splits = defaultdict(set)
        for row in csv.DictReader(stream):
            splits[row["split"]].add(row["subject_id"])
    historical = set(json.loads((RUN_DIR / "triplet-retrain/metrics.json").read_text())["historical_people"])
    if historical & (splits["train"] | splits["val"]):
        raise ValueError("Historical subjects overlap with MobileViT fine-tuning data")
    dev = {row["subject_id"] for row in cache} - historical - splits["train"]
    cv2.setNumThreads(1)
    def load_people(people):
        videos = defaultdict(list)
        for row in cache:
            if row["subject_id"] in people:
                videos[row["video_id"]].append(row)
        batches = list(videos.values())

        def process(index):
            with AI2V2Extractor(onnx_path=frozen["onnx_path"], quality_profile="ai1_accepted",
                                intra_threads=1) as extractor:
                return [row for batch in batches[index::args.workers] for row in cache_video(
                    extractor, batch, ROOT / "cache-v1" / model_hash)]

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            return sorted((row for batch in pool.map(process, range(args.workers)) for row in batch),
                          key=lambda row: (row["video_id"], row["start_seconds"]))

    development = load_people(dev)
    winner, trials = pick_policy(development)
    save_json(ROOT / "selection.json", dict(people=sorted(dev), winner=winner, trials=trials, model_sha256=model_hash))
    print("Policy selected on development people; evaluating frozen historical split.", flush=True)
    test = load_people(historical)
    candidate = winner["policy"]
    reference = measure(test, "legacy", OLD_POLICY)
    aligned = measure(test, "ai1_camera", candidate)
    common = [r for r in test if eligible(r, "legacy") and eligible(r, "ai1_camera")]
    results = dict(historical_people=sorted(historical), legacy=reference,
                   aligned_same_policy=measure(test, "ai1_camera", OLD_POLICY), aligned_candidate=aligned,
                   matched_accepted=dict(old=measure(common, "legacy", OLD_POLICY),
                                         candidate=measure(common, "ai1_camera", candidate)),
                   historical_diagnostics=diagnose(test, ROOT / "historical_errors.csv"),
                   label_scope="UTA-RLDD video-level labels; diagnostics use geometry proxies, not verified events.")
    save_json(ROOT / "evaluation.json", results)
    config = {k: v for k, v in frozen.items() if k != "onnx_path"}
    config.update(candidate, onnx_file="../finetuned/drowsiness_mobilevitv2_ft.onnx", quality_profile="ai1_camera")
    save_json(ROOT / "candidate_config.json", config)
    print(f"Historical aligned accuracy {aligned['accuracy_all']:.2%}; "
          f"accepted {aligned['accuracy_accepted']:.2%}; Unknown {aligned['unknown_rate']:.2%}", flush=True)


if __name__ == "__main__":
    main()
