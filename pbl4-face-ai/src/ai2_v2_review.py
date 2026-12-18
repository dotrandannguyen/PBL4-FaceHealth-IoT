"""Build a local blinded review from frozen errors and import consented pilot triplets."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import html
import json
from pathlib import Path
import random
import re

import cv2

from .ai2_temporal_training import RUN_DIR, open_video
from .ai2_triplet_infer import read_image
from .ai2_upgrade import save_json
from .ai2_v2_audit import OLD_POLICY, ROOT, eligible
from .ai2_v2_features import V2_RUN_DIR
from .ai2_v2_infer import decide_triplet_v2
from .atomic_storage import atomic_write

REVIEW = ROOT / "blind-review"
PILOT = V2_RUN_DIR / "rgb-pilot"
LABELS = ("normal_cues", "fatigue_cues", "insufficient")
OBSERVATIONS = ("head_angle", "single_closed_frame", "persistently_narrow_eyes", "open_mouth", "glasses_or_glare")
PILOT_FIELDS = ("subject_id", "session_id", "split", "capture_source", "consent", "self_report",
                "timestamp_1_ms", "timestamp_2_ms", "timestamp_3_ms", "image_1", "image_2", "image_3")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def select_review():
    evaluation = json.loads((ROOT / "evaluation.json").read_text(encoding="utf-8"))
    selection = json.loads((ROOT / "selection.json").read_text(encoding="utf-8"))
    people = set(evaluation["historical_people"])
    sources = json.loads((V2_RUN_DIR / "uta_codex_cache.json").read_text(encoding="utf-8"))
    sources = {(r["video_id"], r["start_seconds"]): r for r in sources if r["subject_id"] in people}
    rows = []
    for path in sorted((ROOT / "cache-v1" / selection["model_sha256"]).glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            if r["subject_id"] in people and eligible(r, "legacy"):
                predicted = decide_triplet_v2(OLD_POLICY, r["observations"])["label"]
                row = sources[r["video_id"], r["start_seconds"]]
                rows.append({**{k: row[k] for k in ("subject_id", "video_id", "start_seconds", "spacing_seconds")},
                             "video_label": r["label"], "model_label": predicted})
    errors = [r for r in rows if r["video_label"] != r["model_label"]]
    if len(errors) != evaluation["historical_diagnostics"]["accepted_errors"]["samples"]:
        raise ValueError("Cached error count differs from the frozen audit")
    controls = [r for r in rows if r["video_label"] == r["model_label"]]
    rng = random.Random(42)
    rng.shuffle(controls)
    pairs = list(errors)
    for bad in errors:
        candidates = [r for r in controls if r["video_label"] == bad["video_label"]]
        if not candidates:
            raise ValueError("Not enough accepted matches for the control group")
        control = min(candidates, key=lambda row: (row["subject_id"] != bad["subject_id"],
                                                   abs(row["start_seconds"] - bad["start_seconds"])))
        controls.remove(control)
        pairs.append(control)
    rng.shuffle(pairs)
    return {f"R{i:03d}": row for i, row in enumerate(pairs, start=1)}


def export_images(cases):
    image_dir = REVIEW / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    videos = defaultdict(list)
    for case, row in cases.items():
        if not all((image_dir / f"{case}-{i}.jpg").is_file() for i in (1, 2, 3)):
            videos[row["video_id"]].append((case, row))
    for video, rows in videos.items():
        cap, fps = open_video(RUN_DIR / "videos" / video)
        plan = defaultdict(list)
        for case, row in rows:
            anchor = round(row["start_seconds"] * fps)
            step = max(1, round(row["spacing_seconds"] * fps))
            for i in (1, 2, 3):
                plan[anchor + (i - 1) * step].append(image_dir / f"{case}-{i}.jpg")
        try:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, min(plan)):
                raise OSError(f"Cannot seek {video}")
            for index in range(min(plan), max(plan) + 1):
                if not cap.grab():
                    raise OSError(f"Cannot read {video} at frame {index}")
                if index not in plan:
                    continue
                ok, frame = cap.retrieve()
                if not ok:
                    raise OSError(f"Cannot decode {video} at frame {index}")
                h, w = frame.shape[:2]
                if w > 640:
                    frame = cv2.resize(frame, (640, round(h * 640 / w)), interpolation=cv2.INTER_AREA)
                ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 93])
                if not ok:
                    raise OSError("JPEG encoding failed")
                for dest in plan[index]:
                    atomic_write(dest, jpeg.tobytes())
        finally:
            cap.release()
        print(f"Review video complete: {video}", flush=True)


def review_page(cases):
    cue_labels = ("Hơi quay, cúi hoặc ngẩng", "Một ảnh thấy mắt nhắm", "Mí hẹp qua nhiều ảnh",
                  "Miệng mở rõ", "Kính hoặc lóa")
    choices = zip(LABELS, ("Dấu hiệu bình thường", "Có dấu hiệu mỏi hoặc buồn ngủ rõ", "Không đủ bằng chứng"))
    options = '<option value="">Chọn đánh giá</option>' + ''.join(
        f'<option value="{key}">{name}</option>' for key, name in choices)
    checks = ''.join(f'<label><input type="checkbox" name="{key}">{title}</label>'
                     for key, title in zip(OBSERVATIONS, cue_labels))
    cards = []
    for case in cases:
        frames = ''.join(f'<figure><img src="images/{case}-{i}.jpg" loading="lazy" alt="{case} ảnh {i}">'
                         f'<figcaption>Ảnh {i}</figcaption></figure>' for i in (1, 2, 3))
        cards.append(f'<section data-id="{html.escape(case)}"><h2>{case}</h2><div class="frames">{frames}</div>'
                     f'<select aria-label="Đánh giá mẫu {case}">{options}</select><div class="cues">{checks}</div></section>')
    head = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rà soát ba ảnh AI2</title><style>
body{font:16px system-ui,sans-serif;background:#eef2f5;color:#202c39;margin:0 auto;max-width:1160px;padding:0 1rem}
header{position:sticky;top:0;background:#eef2f5;padding:.8rem 0;z-index:1} h1,h2{margin:.15rem 0 .65rem}
section{background:white;padding:1rem;margin:0 0 1rem;border-radius:.5rem}.frames{display:flex;gap:.5rem}
figure{margin:0;min-width:0;flex:1}img{width:100%;object-fit:contain;background:#111} figcaption{font-size:.85rem}
.cues{display:flex;flex-wrap:wrap;gap:.75rem;margin-top:.6rem}select,button,input{font:inherit} select{margin-top:.5rem}
</style><header><h1>Rà soát ba ảnh AI2</h1><p>Chấm dấu hiệu nhìn thấy trong ba ảnh. Dùng Không đủ bằng chứng khi ảnh khó hoặc dấu hiệu mơ hồ. Một lần nhắm mắt hay há miệng riêng lẻ chưa đủ để gán dấu hiệu mệt mỏi.</p>
<label>Mã người rà soát <input id="reviewer" autocomplete="off" placeholder="R01" size="7"></label>
<button id="export">Xuất CSV</button> <output id="progress"></output></header><main>"""
    script = """</main><script>
const cards = [...document.querySelectorAll('section')], reviewer = document.querySelector('#reviewer');
const storageKey = () => 'ai2-blind-review-v1-' + reviewer.value.trim();
const rows = () => cards.map(card => [card.dataset.id, card.querySelector('select').value,
  ...[...card.querySelectorAll('input')].map(input => input.checked ? '1' : '0')]);
const update = () => document.querySelector('#progress').textContent = `${rows().filter(row => row[1]).length}/${cards.length}`;
reviewer.addEventListener('change', () => {
  let saved = new Map();
  try { saved = new Map((JSON.parse(localStorage.getItem(storageKey())) || []).map(row => [row[0], row.slice(1)])); } catch {}
  for (const card of cards) {
    const [label='', ...flags] = saved.get(card.dataset.id) || [];
    card.querySelector('select').value = label;
    card.querySelectorAll('input').forEach((input, index) => input.checked = flags[index] === '1');
  }
  update();
});
document.querySelector('main').addEventListener('change', () => {
  if (reviewer.value.trim()) { try { localStorage.setItem(storageKey(), JSON.stringify(rows())); } catch {} }
  update();
});
document.querySelector('#export').addEventListener('click', () => {
  const name = reviewer.value.trim();
  if (!/^[A-Za-z0-9_-]{1,30}$/.test(name)) { alert('Nhập mã người rà soát trước.'); return; }
  const fields = [...cards[0].querySelectorAll('input')].map(input => input.name);
  const contents = [['reviewer_id','case_id','label',...fields], ...rows().map(row => [name,...row])]
    .map(row => row.join(',')).join('\\n');
  const url = URL.createObjectURL(new Blob([contents], {type:'text/csv;charset=utf-8'}));
  const a = document.createElement('a'); a.href = url; a.download = `ai2-${name}.csv`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 500);
}); update();
</script></html>"""
    return head + "\n".join(cards) + script


def build_review():
    cases = select_review()
    export_images(cases)
    save_json(REVIEW.parent / "review_key.json", cases)
    atomic_write(REVIEW / "index.html", review_page(cases).encode("utf-8"))
    print(f"{len(cases)} blinded cases ready in {REVIEW}", flush=True)


def summarize_review(paths):
    cases = json.loads((REVIEW.parent / "review_key.json").read_text(encoding="utf-8"))
    reviewers = {}
    for path in paths:
        rows = read_csv(path)
        ids = {r["reviewer_id"] for r in rows}
        if len(ids) != 1 or not next(iter(ids)) or ids & reviewers.keys():
            raise ValueError("Each file must belong to a different reviewer")
        if len(rows) != len(cases) or {r["case_id"] for r in rows} != set(cases):
            raise ValueError("Each review must contain every case exactly once")
        if any(r["label"] not in LABELS for r in rows):
            raise ValueError("Complete all judgments, including insufficient where appropriate")
        reviewers[next(iter(ids))] = {r["case_id"]: r["label"] for r in rows}
    a, b = reviewers.values()
    groups = defaultdict(Counter)
    for key, case in cases.items():
        bucket = "original_error" if case["video_label"] != case["model_label"] else "matched_control"
        status = a[key] if a[key] == b[key] else "disagreement"
        groups[bucket][status] += 1
    save_json(REVIEW.parent / "review_summary.json", {"agreement": sum(a[k] == b[k] for k in cases) / len(cases),
              "counts": groups, "scope": "enriched historical diagnostic sample; not a new accuracy benchmark"})


def import_pilot(path):
    rows = read_csv(path)
    if not rows:
        raise ValueError("Provide at least one consented pilot capture")
    if set(rows[0]) != set(PILOT_FIELDS) or any(None in row.values() for row in rows):
        raise ValueError("Use the generated pilot CSV columns")
    existing = PILOT / "manifest.json"
    stored = json.loads(existing.read_text(encoding="utf-8")) if existing.is_file() else {}
    subject_splits = {r["subject_id"]: r["split"] for r in stored.values()}
    for row in rows:
        session, subject = row["session_id"], row["subject_id"]
        if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,40}", value) for value in (session, subject)):
            raise ValueError("Subject and session must use pseudonymous IDs")
        if row["consent"] != "yes" or row["capture_source"] not in ("ai1_webcam", "ai1_esp32"):
            raise ValueError("Each pilot session requires consent and an AI1 frame source")
        if row["self_report"] not in ("normal", "fatigue", "unsure"):
            raise ValueError("Record the participant self-report as normal, fatigue, or unsure")
        if row["split"] not in ("development", "test") or subject_splits.setdefault(subject, row["split"]) != row["split"]:
            raise ValueError("Keep each participant in a single split")
        frame_times = [int(row[f"timestamp_{i}_ms"]) for i in (1, 2, 3)]
        if not frame_times[0] < frame_times[1] < frame_times[2]:
            raise ValueError("Provide chronological frame timestamps")
        images = [(path.parent / row[f"image_{i}"]).resolve() for i in (1, 2, 3)]
        if any(read_image(image) is None for image in images):
            raise ValueError(f"Unreadable image in session {session}")
        content = [image.read_bytes() for image in images]
        if any(not item.startswith(b"\xff\xd8\xff") for item in content):
            raise ValueError("Pilot images must be original JPEG files")
        if len({hashlib.sha256(item).digest() for item in content}) != 3:
            raise ValueError("Provide three distinct chronological JPEGs; start/best/end may duplicate an image")
        metadata = {key: value for key, value in row.items() if key not in {"image_1", "image_2", "image_3"}}
        metadata["image_sha256"] = [hashlib.sha256(item).hexdigest() for item in content]
        if session in stored and stored[session] != metadata:
            raise ValueError(f"Session {session} already exists with different contents")
        if any(r["session_id"] != session and set(r["image_sha256"]) & set(metadata["image_sha256"])
               for r in stored.values()):
            raise ValueError("A pilot image is already assigned to another session")
        for i, item in enumerate(content, start=1):
            atomic_write(PILOT / "sessions" / session / f"{i}.jpg", item)
        stored[session] = metadata
        save_json(existing, stored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-review", action="store_true")
    group.add_argument("--reviews", type=Path, nargs=2)
    group.add_argument("--import-pilot", type=Path)
    group.add_argument("--init-pilot", action="store_true")
    args = parser.parse_args()
    if args.build_review:
        build_review()
    elif args.reviews:
        summarize_review(args.reviews)
    elif args.init_pilot:
        path = PILOT / "intake.csv"
        if not path.exists():
            atomic_write(path, (",".join(PILOT_FIELDS) + "\n").encode("utf-8"))
        print(path, flush=True)
    else:
        import_pilot(args.import_pilot)


if __name__ == "__main__":
    main()
