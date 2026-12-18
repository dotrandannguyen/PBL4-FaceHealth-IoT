"""Evaluate the frozen triplet model against independent session references in DROZY."""

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import time
import zipfile

import cv2
import numpy as np

from .ai2_drozy import ROOT
from .ai2_triplet import SCHEMA, TripletExtractor, predict_triplet
from .ai2_triplet_data import read_three
from .ai2_triplet_infer import load_model
from .ai2_triplet_train import metrics
from .ai2_upgrade import save_json

ANCHORS = tuple(range(45, 541, 45))
TIMESTAMP = "%Y-%m-%d_%H.%M.%S.%f"


def reference(kss, reaction_times_ms):
    reactions = reaction_times_ms[reaction_times_ms >= 100]
    if not 1 <= kss <= 9 or len(reactions) < 30:
        return None, None
    lapse_rate = float(np.mean(reactions >= 500))
    if kss <= 4 and lapse_rate <= .05:
        return "Normal", lapse_rate
    if kss >= 7 and lapse_rate >= .10:
        return "Fatigue", lapse_rate
    return None, lapse_rate


def evaluate(archive, model_path, budget):
    deadline = time.monotonic() + budget * 60
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    bundle = load_model(model_path)
    root = archive.parent
    sessions = []
    cv2.setNumThreads(1)
    with zipfile.ZipFile(archive) as package, TemporaryDirectory(dir=root) as scratch, TripletExtractor() as extractor:
        kss = np.loadtxt(package.open("DROZY/KSS.txt"), dtype=int)
        annotations = {Path(n).stem: n for n in package.namelist()
                       if n.startswith("DROZY/pvt-rt/") and re.fullmatch(r"\d+-\d+\.csv", Path(n).name)}
        if not annotations:
            raise ValueError("DROZY archive contains no PVT timestamp CSVs")
        videos = {Path(member.filename).stem: member for member in package.infolist()
                  if member.filename.startswith("DROZY/videos_i8/")
                  and re.fullmatch(r"\d+-\d+\.mp4", Path(member.filename).name)}
        for session in sorted(videos.keys() | annotations.keys()):
            member = videos.get(session)
            person, test = map(int, session.split("-"))
            score = int(kss[person - 1, test - 1])
            label, lapse_rate = (reference(score, read_reactions(package, annotations[session]))
                                 if session in annotations else (None, None))
            record = dict(session_id=session, subject_id=f"DROZY-{person}", KSS=score,
                          pvt_lapse_rate=lapse_rate, session_reference=label)
            if label is None:
                sessions.append(record)
                continue
            if member is None:
                sessions.append(dict(record, votes={"Unknown": len(ANCHORS)}, prediction="Unknown",
                                     status="video_missing"))
                continue
            path = root / "evaluation-checkpoints" / digest / (session + ".json")
            fingerprint = [SCHEMA, member.CRC, list(ANCHORS)]
            saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if saved.get("fingerprint") == fingerprint:
                results = saved["results"]
            else:
                if time.monotonic() >= deadline:
                    sessions.append(dict(record, status="pending"))
                    continue
                video = Path(scratch) / "video.mp4"
                with package.open(member) as raw, video.open("wb") as destination:
                    shutil.copyfileobj(raw, destination)
                results = [dict(start_seconds=anchor, **predict_triplet(bundle, extractor, read_three(video, anchor)))
                           for anchor in ANCHORS]
                save_json(path, dict(fingerprint=fingerprint, results=results))
            counts = Counter(result["label"] for result in results)
            vote = next((label for label in ("Normal", "Fatigue") if counts[label] > len(ANCHORS) / 2), "Unknown")
            sessions.append(dict(record, votes=counts, prediction=vote, triplets=results))
            print(f"DROZY {session} checkpoint ready.", flush=True)

    assessed = [row for row in sessions if "prediction" in row]
    labels = np.array([row["session_reference"] for row in assessed])
    predictions = np.array([row["prediction"] for row in assessed])
    return dict(dataset="DROZY", camera="near-infrared Kinect", used_for_training_or_thresholds=False,
                evaluation_unit="Session; triplets have no independent labels",
                reference="KSS <=4 and <=5% PVT lapses or KSS >=7 and >=10% PVT lapses; 30+ valid responses",
                prediction_rule="At least 7 of 12 triplets agree, including Unknown in the vote denominator",
                model_sha256=digest, people=len({row["subject_id"] for row in assessed}),
                pending=sum(row.get("status") == "pending" for row in sessions),
                reference_counts=Counter(labels),
                metrics=metrics(labels, predictions) if set(labels) == {"Fatigue", "Normal"} else None,
                sessions=sessions)


def read_reactions(package, member):
    lines = package.read(member).decode("utf-8-sig").splitlines()
    start = datetime.strptime(lines[0].strip(), TIMESTAMP)
    reactions = []
    for line in lines[1:]:
        if not line.strip():
            continue
        stimulus, response = [value.strip() for value in line.split(";")]
        onset = datetime.strptime(stimulus, TIMESTAMP)
        if not 0 <= (onset - start).total_seconds() <= 620:
            raise ValueError(f"PVT stimulus is outside the recorded session in {member}")
        # An empty response field indicates no click. The test times out at 30 s.
        reactions.append((datetime.strptime(response, TIMESTAMP) - onset).total_seconds() * 1000
                         if response else 30_000.)
    return np.asarray(reactions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "DROZY.zip")
    parser.add_argument("--model", type=Path, default=ROOT.parent / "model.joblib")
    parser.add_argument("--budget-minutes", type=float, default=25)
    args = parser.parse_args()
    report = evaluate(args.archive, args.model, args.budget_minutes)
    save_json(args.archive.parent / "external_metrics.json", report)
    print(json.dumps({key: report[key] for key in ("people", "pending", "reference_counts", "metrics")}), flush=True)


if __name__ == "__main__":
    main()
