from __future__ import annotations
import argparse, csv, hashlib, json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

def write_csv(path: Path, rows: list[dict]):
    keys = []
    for row in rows:
        for key in row:
            if key not in keys:
                keys.append(key)
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--split-root", type=Path, default=ROOT / "dataset/digiface/splits_final_seed42_20261128")
    p.add_argument("--processed-root", type=Path, default=ROOT / "dataset/digiface/processed_320")
    p.add_argument("--raw-manifest", type=Path, default=ROOT / "dataset/digiface/selected/raw_manifest.jsonl")
    p.add_argument("--audit-json", type=Path, default=None)
    args = p.parse_args()
    split_root, processed_root = args.split_root.resolve(), args.processed_root.resolve()
    train = read_jsonl(split_root / "train.jsonl")
    val = read_jsonl(split_root / "validation.jsonl")
    test = read_jsonl(split_root / "test.jsonl")
    summary = json.loads((split_root / "split_summary.json").read_text(encoding="utf-8"))
    processed_manifest = read_jsonl(processed_root / "manifest.jsonl")
    raw_rows = read_jsonl(args.raw_manifest.resolve())
    by_split = {"train": train, "validation": val, "test": test}
    identities = {name: sorted({str(r["identity"]) for r in rows}) for name, rows in by_split.items()}
    for name, rows in by_split.items():
        write_csv(split_root / f"{name}_manifest.csv", rows)
    identity_count = Counter(str(r["identity"]) for r in processed_manifest)
    role_by_identity = {}
    for row in train:
        role_by_identity[str(row["identity"])] = "train"
    for name, rows in (("validation", val), ("test", test)):
        for row in rows:
            identity = str(row["identity"])
            role = "known" if row["role"] in {"gallery", "probe"} else "unknown"
            role_by_identity[identity] = f"{name}_{role}"
    with (split_root / "identity_image_counts.csv").open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["person_id", "aligned_image_count", "split_role"])
        w.writeheader()
        for identity in sorted(identity_count):
            w.writerow({"person_id": identity, "aligned_image_count": identity_count[identity],
                        "split_role": role_by_identity.get(identity, "unassigned")})
    identity_sets = [set(identities[k]) for k in ("train", "validation", "test")]
    path_sets = [{str(r["path"]) for r in by_split[k]} for k in ("train", "validation", "test")]
    hash_sets = [{str(r.get("sha256")) for r in by_split[k]} for k in ("train", "validation", "test")]
    gallery_probe_ok = True
    unknown_gallery_ok = True
    for name in ("validation", "test"):
        rows = by_split[name]
        gallery = {str(r["path"]) for r in rows if r["role"] == "gallery"}
        probes = {str(r["path"]) for r in rows if r["role"] in {"probe", "unknown_probe"}}
        gallery_probe_ok &= not bool(gallery & probes)
        gallery_ids = {str(r["identity"]) for r in rows if r["role"] == "gallery"}
        unknown_ids = {str(r["identity"]) for r in rows if r["role"] == "unknown_probe"}
        unknown_gallery_ok &= not bool(gallery_ids & unknown_ids)
    raw_hash_ids = defaultdict(set)
    for row in raw_rows:
        if row.get("sha256"):
            raw_hash_ids[str(row["sha256"])].add(str(row.get("identity")))
    exact_hash_collisions = sum(len(ids) > 1 for ids in raw_hash_ids.values())
    total_images = sum(len(rows) for rows in by_split.values())
    split_info = {
        "state": "CREATED_WITH_HISTORICAL_TEST_CONTAMINATION_WARNING",
        "dataset": "Microsoft DigiFace-1M synthetic subset",
        "seed": 42,
        "target_identity_split": {"train": 0.8, "validation": 0.1, "test": 0.1},
        "actual_identity_counts": {k: len(identities[k]) for k in identities},
        "actual_image_counts": {k: len(by_split[k]) for k in by_split},
        "image_ratios": {k: len(by_split[k]) / total_images for k in by_split},
        "identities_by_split": identities,
        "manifest_sha256": {k: sha(split_root / f"{k}.jsonl") for k in by_split},
        "processed_manifest_sha256": sha(processed_root / "manifest.jsonl"),
        "raw_manifest_sha256": sha(args.raw_manifest.resolve()),
        "gallery_rows": {k: sum(r["role"] == "gallery" for r in by_split[k]) for k in ("validation", "test")},
        "known_probe_rows": {k: sum(r["role"] == "probe" for r in by_split[k]) for k in ("validation", "test")},
        "unknown_probe_rows": {k: sum(r["role"] == "unknown_probe" for r in by_split[k]) for k in ("validation", "test")},
        "historical_note": "The DigiFace source pool and all 100 identity groups were assigned to train/validation/test roles in earlier development. A prior exploratory test was evaluated/viewed. Re-splitting does not create a fully independent final test."
    }
    leakage = {
        "state": "STRUCTURAL_SPLIT_CHECKS_PASS_TEST_INDEPENDENCE_NOT_ESTABLISHED",
        "final_split_identity_disjoint": all(not (identity_sets[i] & identity_sets[j]) for i in range(3) for j in range(i + 1, 3)),
        "final_split_path_disjoint": all(not (path_sets[i] & path_sets[j]) for i in range(3) for j in range(i + 1, 3)),
        "final_split_source_hash_disjoint": all(not (hash_sets[i] & hash_sets[j]) for i in range(3) for j in range(i + 1, 3)),
        "gallery_probe_disjoint": gallery_probe_ok,
        "unknown_absent_from_gallery": unknown_gallery_ok,
        "raw_cross_identity_exact_hash_collision_groups": exact_hash_collisions,
        "session_metadata_available": False,
        "historical_source_pool_used_for_model_development": True,
        "historical_test_was_exploratory_and_seen": True,
        "new_test_is_independent_final_evidence": False,
        "test_use": "Do not use this test to claim an independent final assessment; preserve as exploratory unless a fresh, previously unseen dataset is collected."
    }
    if args.audit_json and args.audit_json.is_file():
        audit = json.loads(args.audit_json.read_text(encoding="utf-8"))
        leakage["aligned_near_duplicate_pairs"] = audit.get("near_duplicate_pairs", [])
        leakage["aligned_near_duplicate_pairs_checked"] = audit.get("near_duplicate_pairs_checked")
        leakage["aligned_near_duplicate_scan_truncated"] = audit.get("near_duplicate_scan_truncated")
        leakage["aligned_exact_duplicate_groups"] = audit.get("exact_duplicate_groups", [])
    for filename, payload in (("split_manifest.json", split_info), ("leakage_report.json", leakage)):
        path = split_root / filename
        if path.exists():
            raise FileExistsError(f"Preserving existing output: {path}")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    stats = [
        "# DigiFace final split statistics",
        "",
        "This split is identity-disjoint for the final training run, but the source pool was used in prior model development. The new Test split is not independent final evidence.",
        "",
        f"- Raw images: {len(raw_rows)} across {len({str(r.get('identity')) for r in raw_rows})} identities.",
        f"- Aligned images: {len(processed_manifest)} across {len(identity_count)} identities.",
        f"- Split seed: {summary.get('seed')}; target identity shares: 80/10/10.",
        f"- Train: {len(train)} images / {len(identities['train'])} identities.",
        f"- Validation: {len(val)} images / {len(identities['validation'])} identities; {split_info['gallery_rows']['validation']} gallery, {split_info['known_probe_rows']['validation']} known probes, {split_info['unknown_probe_rows']['validation']} unknown probes.",
        f"- Test: {len(test)} images / {len(identities['test'])} identities; {split_info['gallery_rows']['test']} gallery, {split_info['known_probe_rows']['test']} known probes, {split_info['unknown_probe_rows']['test']} unknown probes. Prepared only; not opened for final evaluation.",
        "- Preprocessing: InsightFace SCRFD five-point alignment, norm_crop to 112×112; RGB conversion and [0,255] to [-1,1] normalization for IResNet.",
        "- Exact source hash collisions across identities: " + str(exact_hash_collisions) + ".",
        "- Source split manifest confirms no within-split duplicate exclusions; use leakage_report.json for structural and historical caveats.",
        "- Capture-session metadata is unavailable; session independence is not claimed.",
        "",
        "Per-identity aligned-image counts are in identity_image_counts.csv. The original split and raw/aligned image files are preserved."
    ]
    stats_path = split_root / "dataset_statistics.md"
    if stats_path.exists():
        raise FileExistsError(f"Preserving existing output: {stats_path}")
    stats_path.write_text("\n".join(stats) + "\n", encoding="utf-8")
    print(json.dumps({"split_root": str(split_root), "identity_counts": split_info["actual_identity_counts"],
                      "image_counts": split_info["actual_image_counts"],
                      "gallery_probe": {k: {"gallery": split_info["gallery_rows"][k],
                                            "known": split_info["known_probe_rows"][k],
                                            "unknown": split_info["unknown_probe_rows"][k]} for k in ("validation", "test")},
                      "leakage": leakage}, ensure_ascii=False, indent=2))
if __name__ == "__main__":
    main()