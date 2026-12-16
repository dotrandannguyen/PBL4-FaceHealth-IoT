from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
CODE_MANIFEST = "CODE_BUNDLE_MANIFEST.json"
DATA_MANIFEST = "DIGIFACE_DATA_BUNDLE_MANIFEST.json"
MAX_UNCOMPRESSED_BYTES = 5 * 1024**3


def safe_archive_path(name: str, is_dir: bool = False) -> PurePosixPath:
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise ValueError(f"Unsafe ZIP path: {name!r}")
    raw_parts = name.split("/")
    pure = PurePosixPath(name)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in raw_parts):
        raise ValueError(f"Unsafe ZIP path: {name!r}")
    if pure.parts and (":" in pure.parts[0] or pure.parts[0].startswith("~")):
        raise ValueError(f"Unsafe ZIP path: {name!r}")
    for part in pure.parts:
        if part.endswith((".", " ")) or re.search(r'[<>:"|?*]', part):
            raise ValueError(f"Windows-incompatible ZIP path: {name!r}")
        if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part):
            raise ValueError(f"Reserved ZIP path: {name!r}")
    return pure


def _validate_info(info: zipfile.ZipInfo) -> str:
    normalized = info.filename[:-1] if info.is_dir() and info.filename.endswith("/") else info.filename
    safe_archive_path(normalized, info.is_dir())
    mode = (info.external_attr >> 16) & 0o170000
    if mode == stat.S_IFLNK:
        raise ValueError(f"ZIP symlink is forbidden: {info.filename}")
    if info.flag_bits & 0x1:
        raise ValueError(f"Encrypted ZIP members are not accepted: {info.filename}")
    return normalized


def _hash_stream(stream) -> str:
    digest = hashlib.sha256()
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    return digest.hexdigest()


def inspect_archive(path: str | Path, expected_type: str | None = None,
                    check_project_requirements: bool = True) -> dict:
    archive_path = Path(path).resolve()
    if not archive_path.is_file():
        raise FileNotFoundError(archive_path)
    try:
        archive = zipfile.ZipFile(archive_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"Invalid ZIP archive: {archive_path}: {exc}") from exc
    with archive:
        infos = archive.infolist()
        files: dict[str, zipfile.ZipInfo] = {}
        folded: dict[str, str] = {}
        total_uncompressed = 0
        for info in infos:
            normalized = _validate_info(info)
            if info.is_dir():
                continue
            key = normalized.casefold()
            if key in folded:
                raise ValueError(f"Duplicate or case-colliding ZIP entries: {folded[key]} and {normalized}")
            folded[key] = normalized
            files[normalized] = info
            total_uncompressed += info.file_size
        if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
            raise ValueError(f"ZIP expanded size exceeds safe limit: {total_uncompressed} bytes")
        bad_member = archive.testzip()
        if bad_member is not None:
            raise ValueError(f"ZIP CRC failure at member: {bad_member}")
        manifests = [name for name in (CODE_MANIFEST, DATA_MANIFEST) if name in files]
        if len(manifests) != 1:
            raise ValueError(f"ZIP must contain exactly one known root bundle manifest; found {manifests}")
        manifest_name = manifests[0]
        manifest = json.loads(archive.read(manifest_name).decode("utf-8"))
        bundle_type = manifest.get("bundle_type")
        expected_manifest = CODE_MANIFEST if bundle_type == "code" else DATA_MANIFEST if bundle_type == "digiface_aligned_dataset" else None
        if expected_manifest != manifest_name:
            raise ValueError(f"Bundle type and manifest filename disagree: {bundle_type}, {manifest_name}")
        if expected_type and bundle_type != expected_type:
            raise ValueError(f"Expected bundle type {expected_type}, got {bundle_type}")
        entries = manifest.get("files")
        if not isinstance(entries, list) or not entries:
            raise ValueError("Bundle manifest has no file list")
        declared: dict[str, dict] = {}
        declared_folded: set[str] = set()
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError("Malformed bundle manifest entry")
            rel = item.get("path")
            if not isinstance(rel, str):
                raise ValueError("Bundle manifest entry has no path")
            safe_archive_path(rel)
            key = rel.casefold()
            if key in declared_folded:
                raise ValueError(f"Duplicate/case-colliding manifest path: {rel}")
            declared_folded.add(key)
            digest = item.get("sha256")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ValueError(f"Invalid SHA-256 in manifest: {rel}")
            if not isinstance(item.get("bytes"), int) or item["bytes"] < 0:
                raise ValueError(f"Invalid byte count in manifest: {rel}")
            declared[rel] = item
        if set(files) != set(declared) | {manifest_name}:
            unexpected = sorted(set(files) - set(declared) - {manifest_name})
            missing = sorted(set(declared) - set(files))
            raise ValueError(f"ZIP members differ from manifest; unexpected={unexpected[:5]}, missing={missing[:5]}")
        for rel, item in declared.items():
            info = files[rel]
            if info.file_size != item["bytes"]:
                raise ValueError(f"ZIP member length mismatch: {rel}")
            with archive.open(info, "r") as stream:
                digest = _hash_stream(stream)
            if digest.lower() != item["sha256"].lower():
                raise ValueError(f"ZIP member SHA-256 mismatch: {rel}")
        if check_project_requirements:
            _check_contents(bundle_type, set(declared))
        return {
            "state": "BUNDLE_VERIFIED",
            "path": str(archive_path),
            "bundle_type": bundle_type,
            "manifest": manifest_name,
            "manifest_file_count": len(declared),
            "archive_member_count": len(infos),
            "uncompressed_bytes": total_uncompressed,
            "compressed_bytes": archive_path.stat().st_size,
            "zip_crc": "PASS",
            "sha256_files": "PASS",
            "sha256_archive": _sha256_file(archive_path),
        }


def _check_contents(bundle_type: str, names: set[str]) -> None:
    for name in names:
        lower = name.lower()
        parts = PurePosixPath(name).parts
        if lower == ".env" or lower.endswith("/.env") or lower.endswith(".env"):
            raise ValueError(f"Secret-like environment file is forbidden in bundles: {name}")
        if PurePosixPath(name).suffix.lower() in {".sql", ".db", ".sqlite", ".sqlite3", ".mdf", ".ldf"}:
            raise ValueError(f"Database material is forbidden in bundles: {name}")
        if any(part.lower() in {"checkpoints", "raw", "employee_data", "mariadb"} for part in parts):
            raise ValueError(f"Private/raw/production material is forbidden in bundles: {name}")
    if bundle_type == "code":
        required = {
            "configs/train_digiface_gpu.yaml", "configs/evaluation_digiface.yaml",
            "reports/02_weight_compatibility.json", "reports/digiface_ruda_acceptance.json",
            "models/original/buffalo_l/w600k_r50.onnx", "notebooks/digiface_arcface_colab_gpu.ipynb",
            "notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb",
            "scripts/build_autofix_notebook.py", "scripts/simulate_colab_clean_bootstrap.py",
            "scripts/colab_cells/01_bootstrap.py", "scripts/colab_cells/02_environment.py",
            "scripts/colab_cells/03_dataset.py", "scripts/colab_cells/04_verify_weights.py",
            "scripts/colab_cells/05_train.py", "scripts/colab_cells/06_validation.py",
            "scripts/colab_cells/07_model_selection.py", "scripts/colab_cells/08_export.py",
            "scripts/colab_cells/09_evaluate.py", "scripts/colab_cells/10_finalize.py",
            "scripts/colab_cells/11_download_or_resume.py",
            "requirements-colab.txt", "scripts/train.py", "scripts/evaluate.py",
            "scripts/export_onnx.py", "scripts/freeze_selection.py",
            "scripts/verify_colab_bundles.py", "scripts/import_gpu_handoff.py",
            "scripts/finalize_gpu_handoff.py", "scripts/export_resume_bundle.py",
        }
        missing = sorted(required - names)
        if missing:
            raise ValueError(f"Code bundle missing required files: {missing}")
        if not any(name.startswith("src/") and name.endswith(".py") for name in names):
            raise ValueError("Code bundle has no source modules")
    elif bundle_type == "digiface_aligned_dataset":
        required = {
            "dataset/digiface/processed_320/manifest.jsonl",
            "dataset/digiface/splits/train.jsonl",
            "dataset/digiface/splits/validation.jsonl",
            "dataset/digiface/splits/test.jsonl",
            "dataset/digiface/splits/labels.json",
            "dataset/digiface/splits/split_summary.json",
            "reports/digiface_ruda_acceptance.json",
        }
        missing = sorted(required - names)
        if missing:
            raise ValueError(f"Data bundle missing required files: {missing}")
        crops = [name for name in names if name.startswith("dataset/digiface/processed_320/") and name.lower().endswith(".jpg")]
        if len(crops) != 7182:
            raise ValueError(f"Expected 7,182 aligned DigiFace crops, found {len(crops)}")
    else:
        raise ValueError(f"Unknown bundle type: {bundle_type}")


def _sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return _hash_stream(stream)


def verify_extracted_project(root: str | Path) -> dict:
    project = Path(root).resolve()
    records = []
    acceptance_hashes = set()
    for manifest_name, expected in ((CODE_MANIFEST, "code"), (DATA_MANIFEST, "digiface_aligned_dataset")):
        manifest_path = project / manifest_name
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Missing extracted bundle manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("bundle_type") != expected:
            raise ValueError(f"Wrong bundle type in {manifest_path}")
        names = set()
        for item in manifest.get("files", []):
            rel = item["path"]
            pure = safe_archive_path(rel)
            unresolved = project.joinpath(*pure.parts)
            if unresolved.is_symlink():
                raise ValueError(f"Symlink is forbidden in extracted bundle: {rel}")
            target = unresolved.resolve()
            if project not in target.parents or not target.is_file():
                raise FileNotFoundError(f"Missing/outside extracted file: {rel}")
            if target.stat().st_size != int(item["bytes"]) or _sha256_file(target) != item["sha256"]:
                raise ValueError(f"Extracted file failed size/SHA-256: {rel}")
            names.add(rel)
            if rel == "reports/digiface_ruda_acceptance.json":
                acceptance_hashes.add(_sha256_file(target))
        _check_contents(expected, names)
        records.append({"manifest": manifest_name, "bundle_type": expected, "file_count": len(names), "sha256": _sha256_file(manifest_path)})
    if len(acceptance_hashes) != 1:
        raise ValueError("Code/data R-UDA acceptance records are missing or differ")
    return {"state": "EXTRACTED_PROJECT_VERIFIED", "project_root": str(project), "bundles": records}


def verify_pair(code_zip: str | Path, dataset_zip: str | Path) -> dict:
    code = inspect_archive(code_zip, "code")
    dataset = inspect_archive(dataset_zip, "digiface_aligned_dataset")
    return {"state": "BUNDLE_PAIR_VERIFIED", "code": code, "dataset": dataset,
            "automatic_upload": False, "data_transfer_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify local Colab bundle ZIP integrity and contents")
    parser.add_argument("--code-zip", type=Path)
    parser.add_argument("--dataset-zip", type=Path)
    parser.add_argument("--project-root", type=Path)
    parser.add_argument("--verify-extracted", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.verify_extracted:
        if args.project_root is None:
            parser.error("--verify-extracted requires --project-root")
        result = verify_extracted_project(args.project_root)
    else:
        if args.code_zip is None or args.dataset_zip is None:
            parser.error("--code-zip and --dataset-zip are required")
        result = verify_pair(args.code_zip, args.dataset_zip)
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    print(payload)
    if args.output:
        output = args.output.resolve()
        if output.exists():
            raise FileExistsError(f"Preserving existing verification report: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
