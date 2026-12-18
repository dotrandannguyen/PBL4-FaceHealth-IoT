"""Extract clean, subject-disjoint frame-level face crops for MobileViT-v2 fine-tuning."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
from pathlib import Path
import threading

import cv2
import numpy as np

from .ai2_temporal_training import RUN_DIR, discover_videos, open_video
from .ai2_upgrade import save_json
from .ai2_v2_features import AI2V2Extractor, V2_RUN_DIR
from .atomic_storage import atomic_write

FT_ROOT = V2_RUN_DIR / "finetuned"
DATA_ROOT = FT_ROOT / "data"
CROPS_DIR = DATA_ROOT / "crops"
VIDEOS_DIR = RUN_DIR / "videos"

TEST_SUBJECTS = {"F3_36", "F4_41", "F2_15", "F5_54", "F4_37"}
VAL_SUBJECTS = {"F1_04", "F2_18", "F3_31", "F5_51"}

_THREAD_LOCAL = threading.local()
_EXTRACTORS: list[AI2V2Extractor] = []
_LOCK = threading.Lock()


def _get_extractor() -> AI2V2Extractor:
    ext = getattr(_THREAD_LOCAL, "ext", None)
    if ext is None:
        ext = AI2V2Extractor(use_onnx=False, min_sharpness=12.0)
        _THREAD_LOCAL.ext = ext
        with _LOCK:
            _EXTRACTORS.append(ext)
    return ext


def _close_extractors():
    with _LOCK:
        for ext in _EXTRACTORS:
            ext.close()
        _EXTRACTORS.clear()


def _split_for(subject: str) -> str:
    if subject in TEST_SUBJECTS:
        return "test"
    if subject in VAL_SUBJECTS:
        return "val"
    return "train"


def _usable_obs(obs: dict | None) -> bool:
    if obs is None:
        return False
    return abs(obs["roll"]) <= 35.0 and abs(obs["yaw"]) <= 40.0 and abs(obs["pitch"]) <= 45.0


def _save_crop(crop: np.ndarray, rel_path: Path) -> str:
    target = CROPS_DIR / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    resized = cv2.resize(crop, (224, 224), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise OSError(f"Failed to encode {target}")
    atomic_write(target, buf.tobytes())
    return rel_path.as_posix()


def _scan_video_frames(path: Path, stride_sec: float, max_frames: int | None = None) -> list[tuple[float, dict]]:
    cap, fps = open_video(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    stride = max(1, round(stride_sec * fps))
    ext = _get_extractor()
    kept = []
    try:
        indices = range(round(3 * fps), max(0, total - round(1 * fps)), stride)
        for frame_idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            obs, _ = ext.observe(frame, with_onnx=False)
            if not _usable_obs(obs):
                continue
            kept.append((frame_idx / fps, obs))
            if max_frames is not None and len(kept) >= max_frames:
                break
    finally:
        cap.release()
    return kept


def _process_subject(item):
    subject, paths = item
    done_file = DATA_ROOT / f"done_{subject}.json"
    if done_file.is_file():
        return json.loads(done_file.read_text(encoding="utf-8"))

    normal_path = paths["Normal"]
    fatigue_path = paths["Fatigue"]
    split = _split_for(subject)

    # 1. Scan Normal video (stride 8s, max 45 frames) to build per-subject baseline & Normal crops
    n_obs = _scan_video_frames(normal_path, stride_sec=8.0, max_frames=45)
    if not n_obs:
        save_json(done_file, [])
        print(f"[FT-Data] {subject}: 0 Normal usable frames, skipped", flush=True)
        return []

    base_blink = float(np.median([o["blink_min"] for _, o in n_obs]))
    base_ear = float(np.median([o["ear_mean"] for _, o in n_obs]))

    open_pool, talk_pool = [], []
    for sec, o in n_obs:
        if o["blink_min"] <= base_blink + 0.08 and o["jaw_open"] < 0.25:
            open_pool.append((sec, "open", o))
        elif 0.20 <= o["jaw_open"] < 0.45 and o["squint_mean"] < 0.20 and o["blink_min"] <= base_blink + 0.10:
            talk_pool.append((sec, "talk", o))
        else:
            o.pop("_crop", None)

    picked_normal = []
    for pool, quota in ((talk_pool, 25), (open_pool, 80)):
        if not pool:
            continue
        take = min(quota, max(0, 80 - len(picked_normal)), len(pool))
        if take > 0:
            idxs = np.linspace(0, len(pool) - 1, take, dtype=int)
            chosen_set = set(idxs.tolist())
            for i, entry in enumerate(pool):
                if i in chosen_set:
                    picked_normal.append(entry)
                else:
                    entry[2].pop("_crop", None)
        else:
            for entry in pool:
                entry[2].pop("_crop", None)

    rows = []
    for idx, (sec, subtype, o) in enumerate(picked_normal):
        rel = _save_crop(o.pop("_crop"), Path(split) / subject / f"N_{idx:03d}_{subtype}.jpg")
        rows.append({
            "crop_path": rel, "subject_id": subject, "split": split, "label": "Normal",
            "subtype": subtype, "seconds": round(sec, 2),
            "blink_min": round(o["blink_min"], 4), "ear_mean": round(o["ear_mean"], 4),
            "jaw_open": round(o["jaw_open"], 4), "sharpness": round(o["sharpness"], 2),
        })

    # 2. Scan Fatigue video (stride 4s) for genuine visual cues (eye_closed, droopy, yawn)
    f_obs = _scan_video_frames(fatigue_path, stride_sec=4.0, max_frames=None)
    pools = {"eye_closed": [], "yawn": [], "droopy": []}
    for sec, o in f_obs:
        is_closed = o["blink_min"] >= 0.55
        is_yawn = o["jaw_open"] >= 0.50 and o["squint_mean"] >= 0.20
        is_droopy = (
            (o["blink_min"] - base_blink >= 0.16 and o["ear_mean"] <= base_ear * 0.82)
            or (o["blink_min"] >= 0.28 and o["squint_mean"] >= 0.35 and o["blink_min"] - base_blink >= 0.10)
        )
        if is_yawn:
            subtype = "yawn"
        elif is_closed:
            subtype = "eye_closed"
        elif is_droopy:
            subtype = "droopy"
        else:
            o.pop("_crop", None)
            continue
        # Enforce >= 2s spacing within subtype
        if not pools[subtype] or sec - pools[subtype][-1][0] >= 2.0:
            pools[subtype].append((sec, subtype, o))
        else:
            o.pop("_crop", None)

    picked_fatigue = []
    # Balance up to 100 per subject (prioritize rarer yawn & droopy, then eye_closed)
    for subtype, quota in (("yawn", 34), ("droopy", 40), ("eye_closed", 40)):
        pool = pools[subtype]
        if not pool:
            continue
        take = min(quota, max(0, 100 - len(picked_fatigue)), len(pool))
        if take > 0:
            idxs = np.linspace(0, len(pool) - 1, take, dtype=int)
            chosen_set = set(idxs.tolist())
            for i, entry in enumerate(pool):
                if i in chosen_set:
                    picked_fatigue.append(entry)
                else:
                    entry[2].pop("_crop", None)
        else:
            for entry in pool:
                entry[2].pop("_crop", None)

    for idx, (sec, subtype, o) in enumerate(picked_fatigue):
        rel = _save_crop(o.pop("_crop"), Path(split) / subject / f"F_{idx:03d}_{subtype}.jpg")
        rows.append({
            "crop_path": rel, "subject_id": subject, "split": split, "label": "Fatigue",
            "subtype": subtype, "seconds": round(sec, 2),
            "blink_min": round(o["blink_min"], 4), "ear_mean": round(o["ear_mean"], 4),
            "jaw_open": round(o["jaw_open"], 4), "sharpness": round(o["sharpness"], 2),
        })

    save_json(done_file, rows)
    counts = Counter(r["subtype"] for r in rows)
    print(f"[FT-Data | {split:5s}] {subject}: {len(rows)} crops {dict(counts)}", flush=True)
    return rows


def render_grid(rows: list[dict]):
    rng = np.random.default_rng(42)
    train_f = [r for r in rows if r["split"] == "train" and r["label"] == "Fatigue"]
    train_n = [r for r in rows if r["split"] == "train" and r["label"] == "Normal"]
    if not train_f or not train_n:
        return
    # Sample up to 10 from each fatigue subtype (total 30) and 30 Normal
    f_pick = []
    for sub in ("droopy", "eye_closed", "yawn"):
        pool = [r for r in train_f if r["subtype"] == sub]
        if pool:
            idxs = rng.choice(len(pool), size=min(10, len(pool)), replace=False)
            f_pick.extend(pool[i] for i in idxs)
    while len(f_pick) < min(30, len(train_f)):
        cand = train_f[int(rng.integers(len(train_f)))]
        if cand not in f_pick:
            f_pick.append(cand)
    n_idxs = rng.choice(len(train_n), size=min(30, len(train_n)), replace=False)
    n_pick = [train_n[i] for i in n_idxs]

    def make_tile(r):
        img = cv2.imread(str(CROPS_DIR / r["crop_path"]))
        tile = cv2.resize(img, (128, 128), interpolation=cv2.INTER_AREA)
        color = (70, 90, 255) if r["label"] == "Fatigue" else (80, 210, 90)
        cv2.rectangle(tile, (0, 0), (127, 22), (18, 22, 26), -1)
        cv2.putText(tile, f"{r['subject_id']} {r['subtype']}", (4, 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.36, color, 1, cv2.LINE_AA)
        return tile

    all_tiles = [make_tile(r) for r in f_pick[:30]] + [make_tile(r) for r in n_pick[:30]]
    cols = 10
    rows_img = []
    for i in range(0, len(all_tiles), cols):
        chunk = all_tiles[i:i + cols]
        while len(chunk) < cols:
            chunk.append(np.zeros((128, 128, 3), dtype=np.uint8))
        rows_img.append(np.hstack(chunk))
    if rows_img:
        cv2.imwrite(str(FT_ROOT / "train_samples_grid.jpg"), np.vstack(rows_img), [int(cv2.IMWRITE_JPEG_QUALITY), 90])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    FT_ROOT.mkdir(parents=True, exist_ok=True)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    videos = discover_videos(VIDEOS_DIR)
    by_subj = {}
    for (subj, lbl), path in videos.items():
        by_subj.setdefault(subj, {})[lbl] = path
    pairs = [(s, p) for s, p in sorted(by_subj.items()) if "Normal" in p and "Fatigue" in p]

    cv2.setNumThreads(1)
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            all_rows = [r for chunk in ex.map(_process_subject, pairs) for r in chunk]
    finally:
        _close_extractors()

    if not all_rows:
        raise RuntimeError("No crops extracted")

    fields = list(all_rows[0].keys())
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(all_rows)
    atomic_write(DATA_ROOT / "manifest.csv", buf.getvalue().encode("utf-8"))

    render_grid(all_rows)
    summary = {}
    for split in ("train", "val", "test"):
        sub = [r for r in all_rows if r["split"] == split]
        summary[split] = {
            "total": len(sub),
            "subjects": len({r["subject_id"] for r in sub}),
            "labels": dict(Counter(r["label"] for r in sub)),
            "subtypes": dict(Counter(r["subtype"] for r in sub)),
        }
    save_json(DATA_ROOT / "summary.json", summary)
    print("Dataset summary:", json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
