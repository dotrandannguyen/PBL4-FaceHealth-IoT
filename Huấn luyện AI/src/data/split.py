from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from src.utils.io import read_jsonl, write_json_atomic, write_jsonl

ROOT = Path(__file__).resolve().parents[2]


def load_session_map(path: str | Path) -> dict[str, str]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Session metadata is required for leakage-resistant evaluation: {path} "
            "(columns: path,session_id)"
        )
    result = {}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"path", "session_id"}.issubset(reader.fieldnames or []):
            raise ValueError("sessions.csv must have path and session_id columns")
        for row in reader:
            rel = Path(row["path"].strip().replace("\\", "/")).as_posix()
            session = row["session_id"].strip()
            if not rel or not session:
                raise ValueError("Every sessions.csv row needs path and session_id")
            if rel in result:
                raise ValueError(f"Duplicate source path in sessions.csv: {rel}")
            result[rel] = session
    return result


def make_splits(processed_manifest: str | Path, session_csv: str | Path,
                output_root: str | Path, seed: int = 20261122) -> dict:
    records = read_jsonl(processed_manifest)
    sessions = load_session_map(session_csv)
    output_root = Path(output_root)
    grouped = defaultdict(list)
    missing_sessions = []
    for row in records:
        source_rel = str(row["source_rel"]).replace("\\", "/")
        session = sessions.get(source_rel)
        if not session:
            missing_sessions.append(source_rel)
            continue
        grouped[str(row["identity"])].append({
            "identity": str(row["identity"]),
            "path": str(row["processed_rel"]).replace("\\", "/"),
            "source_rel": source_rel,
            "session_id": session,
        })
    if missing_sessions:
        raise ValueError(f"Missing session labels for {len(missing_sessions)} processed images; add them to sessions.csv")
    identities = sorted(grouped)
    warnings = []
    if len(identities) < 6:
        result = {"state": "INSUFFICIENT_DATA", "identity_count": len(identities),
                  "image_count": len(records), "required_identity_count": 6,
                  "warnings": ["Need at least two training identities plus separate validation/test registered and unknown identities."],
                  "split_files_written": False}
        write_json_atomic(output_root / "split_summary.json", result)
        return result
    for identity, items in grouped.items():
        if len(items) < 2:
            warnings.append(f"{identity}: fewer than two aligned images")
    if warnings:
        result = {"state": "INSUFFICIENT_DATA", "identity_count": len(identities),
                  "image_count": len(records), "warnings": warnings,
                  "split_files_written": False}
        write_json_atomic(output_root / "split_summary.json", result)
        return result

    rng = random.Random(seed)
    shuffled = identities[:]
    rng.shuffle(shuffled)
    train_count = max(2, round(len(shuffled) * 0.60))
    train_count = min(train_count, len(shuffled) - 4)
    remaining = len(shuffled) - train_count
    role_names = ["validation_registered", "test_registered",
                  "validation_unknown", "test_unknown"]
    role_weights = [0.375, 0.375, 0.125, 0.125]
    role_counts = [1] * 4
    extras = remaining - 4
    exact = [weight * extras for weight in role_weights]
    for index, value in enumerate(exact):
        role_counts[index] += int(value)
    leftover = remaining - sum(role_counts)
    order = sorted(range(4), key=lambda index: (exact[index] - int(exact[index]), -index), reverse=True)
    for index in order[:leftover]:
        role_counts[index] += 1

    cursor = 0
    assignments = {}
    assignments["train"] = shuffled[cursor:cursor + train_count]
    cursor += train_count
    for role, count in zip(role_names, role_counts, strict=True):
        assignments[role] = shuffled[cursor:cursor + count]
        cursor += count

    insufficient = []
    for role in ("validation_registered", "test_registered"):
        for identity in assignments[role]:
            if len({item["session_id"] for item in grouped[identity]}) < 2:
                insufficient.append(f"{identity}: registered {role} needs at least two sessions")
    for identity in assignments["train"]:
        if len(grouped[identity]) < 2:
            insufficient.append(f"{identity}: training identity needs at least two aligned images")
    if insufficient:
        result = {"state": "INSUFFICIENT_DATA", "identity_count": len(identities),
                  "image_count": len(records), "warnings": insufficient,
                  "split_files_written": False}
        write_json_atomic(output_root / "split_summary.json", result)
        return result

    train_rows = []
    for label, identity in enumerate(assignments["train"]):
        for item in grouped[identity]:
            train_rows.append({**item, "split": "train", "role": "train", "label": label})
    labels = {identity: index for index, identity in enumerate(assignments["train"])}

    def evaluation_rows(registered: list[str], unknown: list[str], split_name: str) -> list[dict]:
        rows = []
        for identity in registered:
            by_session = defaultdict(list)
            for item in grouped[identity]:
                by_session[item["session_id"]].append(item)
            session_ids = sorted(by_session)
            rng.shuffle(session_ids)
            probe_session = session_ids[-1]
            for session_id, items in by_session.items():
                role = "probe" if session_id == probe_session else "gallery"
                rows.extend({**item, "split": split_name, "role": role} for item in items)
        for identity in unknown:
            rows.extend({**item, "split": split_name, "role": "unknown_probe"}
                        for item in grouped[identity])
        return rows

    validation_rows = evaluation_rows(assignments["validation_registered"],
                                      assignments["validation_unknown"], "validation")
    test_rows = evaluation_rows(assignments["test_registered"],
                                assignments["test_unknown"], "test")
    sets = {name: set(values) for name, values in assignments.items()}
    if any(sets[left] & sets[right] for left in sets for right in sets if left != right):
        raise AssertionError("Identity leakage detected between split roles")
    for name, rows in (("train", train_rows), ("validation", validation_rows), ("test", test_rows)):
        write_jsonl(output_root / f"{name}.jsonl", rows)
    write_json_atomic(output_root / "labels.json", labels)
    summary = {
        "state": "READY_WITH_WARNINGS" if len(identities) < 20 else "READY",
        "seed": seed,
        "identity_count": len(identities),
        "image_count": len(records),
        "identity_counts_by_role": {name: len(value) for name, value in assignments.items()},
        "image_counts": {"train": len(train_rows), "validation": len(validation_rows), "test": len(test_rows)},
        "validation_gallery_identity_count": len(assignments["validation_registered"]),
        "validation_unknown_identity_count": len(assignments["validation_unknown"]),
        "test_gallery_identity_count": len(assignments["test_registered"]),
        "test_unknown_identity_count": len(assignments["test_unknown"]),
        "identity_overlap": False,
        "evaluation_session_overlap": False,
        "warnings": (["Fewer than 20 identities: validation and test metrics will be statistically weak."]
                     if len(identities) < 20 else []),
        "split_files_written": True,
    }
    write_json_atomic(output_root / "split_summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Split by identity and distinct capture session")
    parser.add_argument("--manifest", type=Path, default=ROOT / "dataset/processed/manifest.jsonl")
    parser.add_argument("--sessions", type=Path, default=ROOT / "dataset/raw/sessions.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "dataset/splits")
    parser.add_argument("--seed", type=int, default=20261122)
    args = parser.parse_args()
    result = make_splits(args.manifest, args.sessions, args.output, args.seed)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["split_files_written"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
