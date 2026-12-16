from __future__ import annotations
import argparse, json, random, shutil, uuid
from collections import defaultdict
from pathlib import Path
from src.data.lfw import project_path, sha256_file
from src.utils.io import read_jsonl, write_json_atomic, write_jsonl

ROOT = Path(__file__).resolve().parents[2]

def make_lfw_splits(processed_manifest, raw_manifest, processed_root, output_root,
                    train_identities, validation_known_identities, test_known_identities,
                    unknown_identities_per_split, seed=20261122, train_images_per_identity=0,
                    evaluation_images_per_identity=0,
                    dataset_name="LFW funneled exploratory experiment", limitations=None):
    manifest_path, raw_path = project_path(processed_manifest), project_path(raw_manifest)
    image_root, output = project_path(processed_root), project_path(output_root)
    requested = (train_identities, validation_known_identities,
                 test_known_identities, unknown_identities_per_split)
    if any(int(n) < 1 for n in requested) or train_images_per_identity < 0:
        raise ValueError("Identity counts must be positive; image cap must be non-negative")
    if evaluation_images_per_identity == 1 or evaluation_images_per_identity < 0:
        raise ValueError("Evaluation image cap must be zero (all) or at least two")
    if output.exists():
        raise FileExistsError(f"Split output exists; preserving it: {output}")

    raw_rows = read_jsonl(raw_path)
    status, digest_by_source, hash_ids = {}, {}, defaultdict(set)
    for row in raw_rows:
        path, identity = str(row.get("path") or ""), str(row.get("identity") or "")
        if not path or not identity or path in status:
            raise ValueError(f"Invalid/duplicate raw-manifest entry: {path!r}")
        status[path] = row.get("status")
        if row.get("sha256"):
            digest_by_source[path] = str(row["sha256"])
            hash_ids[str(row["sha256"])].add(identity)
        elif row.get("status") == "readable":
            raise ValueError(f"Readable raw image lacks SHA-256: {path}")
    conflicting_hashes = {h for h, ids in hash_ids.items() if len(ids) > 1}

    grouped, seen_src, seen_proc = defaultdict(list), set(), set()
    same_identity_duplicates = 0
    conflict_rows = 0
    kept_hashes = defaultdict(set)
    for row in read_jsonl(manifest_path):
        identity, source_rel, processed_rel = (str(row.get(k) or "")
                                               for k in ("identity", "source_rel", "processed_rel"))
        if not identity or not source_rel or not processed_rel:
            raise ValueError("Processed rows require identity, source_rel and processed_rel")
        if source_rel in seen_src or processed_rel in seen_proc:
            raise ValueError(f"Duplicate manifest path: {source_rel}")
        seen_src.add(source_rel); seen_proc.add(processed_rel)
        if status.get(source_rel) != "readable" or source_rel not in digest_by_source:
            raise ValueError(f"Processed image lacks readable raw provenance: {source_rel}")
        digest = digest_by_source[source_rel]
        image_path = (image_root / processed_rel).resolve()
        if image_root not in image_path.parents or not image_path.is_file():
            raise FileNotFoundError(f"Processed image missing/outside root: {processed_rel}")
        if digest in conflicting_hashes:
            conflict_rows += 1
            continue
        if digest in kept_hashes[identity]:
            same_identity_duplicates += 1
            continue
        kept_hashes[identity].add(digest)
        grouped[identity].append({"identity": identity, "path": processed_rel.replace("\\", "/"),
                                  "source_rel": source_rel, "sha256": digest,
                                  "processed_sha256": sha256_file(image_path)})

    eligible = [identity for identity, rows in grouped.items() if len(rows) >= 2]
    rng = random.Random(seed)
    eligible.sort()
    rng.shuffle(eligible)
    n_train, n_vknown, n_tknown, n_unknown = requested
    n_registered = n_train + n_vknown + n_tknown
    if len(eligible) < n_registered:
        raise ValueError(f"Need {n_registered} identities with >=2 unique aligned images; found {len(eligible)}")
    train_ids = eligible[:n_train]
    val_ids = eligible[n_train:n_train+n_vknown]
    test_ids = eligible[n_train+n_vknown:n_registered]
    used = set(train_ids + val_ids + test_ids)
    unknown_pool = [identity for identity in grouped if identity not in used]
    unknown_pool.sort(); rng.shuffle(unknown_pool)
    if len(unknown_pool) < 2*n_unknown:
        raise ValueError(f"Need {2*n_unknown} disjoint unknown identities; found {len(unknown_pool)}")
    val_unknown, test_unknown = unknown_pool[:n_unknown], unknown_pool[n_unknown:2*n_unknown]

    train_rows = []
    labels = {identity: index for index, identity in enumerate(sorted(train_ids))}
    for identity in sorted(train_ids):
        rows = list(grouped[identity]); rng.shuffle(rows)
        if train_images_per_identity:
            rows = rows[:train_images_per_identity]
        if len(rows) < 2:
            raise ValueError(f"Training identity has <2 selected images: {identity}")
        train_rows.extend({**row, "split": "train", "role": "train",
                           "label": labels[identity]} for row in rows)

    def evaluation_rows(known, unknown, split_name):
        result = []
        for identity in sorted(known):
            images = list(grouped[identity]); rng.shuffle(images)
            if evaluation_images_per_identity:
                images = images[:evaluation_images_per_identity]
            if len(images) < 2:
                raise ValueError(f"Need distinct gallery and probe images for {identity}")
            result.append({**images[0], "split": split_name, "role": "gallery"})
            result.extend({**image, "split": split_name, "role": "probe"} for image in images[1:])
        for identity in sorted(unknown):
            images = list(grouped[identity]); rng.shuffle(images)
            if evaluation_images_per_identity:
                images = images[:evaluation_images_per_identity]
            result.extend({**image, "split": split_name, "role": "unknown_probe"}
                          for image in images)
        return result

    validation = evaluation_rows(val_ids, val_unknown, "validation")
    test = evaluation_rows(test_ids, test_unknown, "test")
    id_sets = [{r["identity"] for r in rows} for rows in (train_rows, validation, test)]
    if any(id_sets[i] & id_sets[j] for i in range(3) for j in range(i+1, 3)):
        raise AssertionError("Identity leakage across split roles")
    path_sets = [{r["path"] for r in rows} for rows in (train_rows, validation, test)]
    hash_sets = [{r["sha256"] for r in rows} for rows in (train_rows, validation, test)]
    if any(path_sets[i] & path_sets[j] or hash_sets[i] & hash_sets[j]
           for i in range(3) for j in range(i+1, 3)):
        raise AssertionError("Image path or exact-image leakage across splits")

    summary = {
        "state": "READY_WITH_WARNINGS", "dataset": "LFW funneled exploratory experiment",
        "seed": seed, "dataset": dataset_name, "aligned_identity_count": len(grouped),
        "eligible_identity_count_at_least_two_unique_images": len(eligible),
        "identity_counts": {"train": len(train_ids), "validation_registered": len(val_ids),
                            "test_registered": len(test_ids), "validation_unknown": len(val_unknown),
                            "test_unknown": len(test_unknown)},
        "image_counts": {"train": len(train_rows), "validation": len(validation), "test": len(test)},
        "exact_duplicates_excluded_within_identity": same_identity_duplicates,
        "cross_identity_hash_conflict_rows_excluded": conflict_rows,
        "identity_overlap": False, "image_path_overlap": False, "exact_hash_overlap": False,
        "session_metadata_available": False,
        "gallery_probe_rule": "one distinct image as gallery, remaining unique images as known probes",
        "limitations": list(limitations) if limitations is not None else [
            "LFW does not provide capture-session metadata; cross-session independence is not claimed.",
            "LFW is exploratory and may overlap identities/images used for Buffalo pretraining.",
            "Public-figure web photos are not representative of employee attendance cameras.",
            "Pilot identity counts must be reported; this split alone cannot establish broad generalization."
        ],
        "split_files_written": True
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent / f".{output.name}.staging-{uuid.uuid4().hex}"
    stage.mkdir()
    try:
        write_jsonl(stage / "train.jsonl", train_rows)
        write_jsonl(stage / "validation.jsonl", validation)
        write_jsonl(stage / "test.jsonl", test)
        write_json_atomic(stage / "labels.json", labels)
        write_json_atomic(stage / "split_summary.json", summary)
        if output.exists():
            raise FileExistsError(f"Split output appeared during generation: {output}")
        stage.rename(output)
    except Exception:
        stage_abs, parent_abs = stage.resolve(), output.parent.resolve()
        if stage_abs.parent == parent_abs and stage_abs.name.startswith(f".{output.name}.staging-"):
            shutil.rmtree(stage_abs)
        raise
    return summary

def main():
    p = argparse.ArgumentParser(description="Identity-disjoint LFW split without fabricated session IDs")
    p.add_argument("--manifest", type=Path, default=ROOT/"dataset/lfw/prepared/processed/manifest.jsonl")
    p.add_argument("--raw-manifest", type=Path, default=ROOT/"dataset/lfw/prepared/raw_manifest.jsonl")
    p.add_argument("--processed-root", type=Path, default=ROOT/"dataset/lfw/prepared/processed")
    p.add_argument("--output", type=Path, default=ROOT/"dataset/lfw/prepared/splits")
    p.add_argument("--seed", type=int, default=20261122)
    p.add_argument("--train-identities", type=int, required=True)
    p.add_argument("--validation-known-identities", type=int, required=True)
    p.add_argument("--test-known-identities", type=int, required=True)
    p.add_argument("--unknown-identities-per-split", type=int, required=True)
    p.add_argument("--train-images-per-identity", type=int, default=0,
                   help="0 retains all unique images for selected train identities")
    a = p.parse_args()
    result = make_lfw_splits(a.manifest, a.raw_manifest, a.processed_root, a.output,
        a.train_identities, a.validation_known_identities, a.test_known_identities,
        a.unknown_identities_per_split, a.seed, a.train_images_per_identity)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
