from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.utils.io import read_jsonl, sha256_file


def _project_file(relative: str) -> Path:
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "\\" in relative:
        raise ValueError(f"Unsafe bundle path: {relative}")
    candidate = ROOT / Path(*pure.parts)
    if candidate.is_symlink():
        raise ValueError(f"Symbolic links are not allowed in bundle inputs: {relative}")
    path = candidate.resolve()
    if ROOT.resolve() not in path.parents or not path.is_file():
        raise ValueError(f"Bundle source is missing, linked, or outside project: {relative}")
    return path


def _acceptance() -> dict:
    path = _project_file("reports/digiface_ruda_acceptance.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    if "user-provided" not in str(record.get("record_type", "")).lower():
        raise ValueError("DigiFace bundle blocked: no user-provided R-UDA acceptance record")
    terms = str(record.get("terms_source_url", ""))
    confirmation = str(record.get("confirmation_text", "")).lower()
    if "github.com/microsoft/digiface1m" not in terms.lower():
        raise ValueError("DigiFace bundle blocked: terms source is not Microsoft DigiFace-1M")
    if "non-commercial" not in confirmation and "phi thương mại" not in confirmation:
        raise ValueError("DigiFace bundle blocked: non-commercial scope is not recorded")
    if "academic" not in confirmation and "học thuật" not in confirmation:
        raise ValueError("DigiFace bundle blocked: academic research scope is not recorded")
    return record


def _code_files() -> dict[Path, str]:
    required = [
        "README.md", "requirements.txt", "requirements-colab.txt",
        "configs/train_digiface_gpu.yaml", "configs/evaluation_digiface.yaml",
        "configs/lr_sweep/A_layer4_lr1e-5.yaml",
        "configs/lr_sweep/B_layer4_lr3e-6.yaml",
        "configs/lr_sweep/C_layer3_lr1e-6.yaml",
        "reports/02_weight_compatibility.json", "reports/digiface_ruda_acceptance.json",
        "reports/digiface_cloud_processing_authorization_20261128.json",
        "reports/14_ARCFACE_ABC_GPU_EXPERIMENT_20261128.md",
        "models/original/buffalo_l/w600k_r50.onnx",
        "notebooks/digiface_arcface_colab_gpu.ipynb",
        "notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb",
        "notebooks/digiface_arcface_lr_sweep_colab.ipynb",
        "scripts/build_autofix_notebook.py",
        "configs/final/final_train_20261128_seed42.yaml",
        "configs/final/final_evaluation_20261128_seed42.yaml",
        "notebooks/digiface_arcface_final_colab.ipynb",
    ]
    paths = {_project_file(item) for item in required}
    for folder in (ROOT / "src", ROOT / "scripts", ROOT / "tests"):
        paths.update(path.resolve() for path in folder.rglob("*.py")
                     if path.is_file() and not path.is_symlink())
    final_summary_path = ROOT / "dataset/digiface/splits_final_seed42_20261128/split_summary.json"
    final_summary = json.loads(final_summary_path.read_text(encoding="utf-8"))
    if final_summary.get("state") not in {"READY", "READY_WITH_WARNINGS"}:
        raise ValueError(f"Final DigiFace split is not ready: {final_summary.get('state')}")
    if any(final_summary.get(key) is not False for key in
           ("identity_overlap", "image_path_overlap", "exact_hash_overlap")):
        raise ValueError("Final DigiFace split reports identity/path/hash leakage")
    return {path: path.relative_to(ROOT).as_posix() for path in paths}


def _dataset_files() -> dict[Path, str]:
    _acceptance()
    processed = _project_file("dataset/digiface/processed_320/manifest.jsonl")
    split_root = ROOT / "dataset/digiface/splits"
    required = [
        "dataset/digiface/processed_320/manifest.jsonl",
        "dataset/digiface/splits/train.jsonl",
        "dataset/digiface/splits/validation.jsonl",
        "dataset/digiface/splits/test.jsonl",
        "dataset/digiface/splits/labels.json",
        "dataset/digiface/splits/split_summary.json",
        "dataset/digiface/selected/raw_manifest.jsonl",
        "dataset/digiface/splits_final_seed42_20261128/train.jsonl",
        "dataset/digiface/splits_final_seed42_20261128/validation.jsonl",
        "dataset/digiface/splits_final_seed42_20261128/test.jsonl",
        "dataset/digiface/splits_final_seed42_20261128/labels.json",
        "dataset/digiface/splits_final_seed42_20261128/split_summary.json",
        "dataset/digiface/splits_final_seed42_20261128/train_manifest.csv",
        "dataset/digiface/splits_final_seed42_20261128/validation_manifest.csv",
        "dataset/digiface/splits_final_seed42_20261128/test_manifest.csv",
        "dataset/digiface/splits_final_seed42_20261128/identity_image_counts.csv",
        "dataset/digiface/splits_final_seed42_20261128/split_manifest.json",
        "dataset/digiface/splits_final_seed42_20261128/leakage_report.json",
        "dataset/digiface/splits_final_seed42_20261128/dataset_statistics.md",
        "reports/digiface_ruda_acceptance.json",
        "reports/digiface_cloud_processing_authorization_20261128.json",
    ]
    paths = {_project_file(item) for item in required}
    rows = read_jsonl(processed)
    if not rows:
        raise ValueError("DigiFace bundle blocked: processed manifest is empty")
    for row in rows:
        relative = row.get("processed_rel")
        expected_identity = row.get("identity")
        if not relative or not expected_identity:
            raise ValueError("Processed manifest has a row without processed_rel or identity")
        image = _project_file("dataset/digiface/processed_320/" + str(relative))
        digest = row.get("processed_sha256")
        if digest and sha256_file(image) != digest:
            raise ValueError(f"Processed DigiFace crop failed its manifest hash: {relative}")
        paths.add(image)
    summary = json.loads((split_root / "split_summary.json").read_text(encoding="utf-8"))
    if summary.get("state") not in {"READY", "READY_WITH_WARNINGS"}:
        raise ValueError(f"DigiFace split is not ready: {summary.get('state')}")
    if any(summary.get(key) is not False for key in
           ("identity_overlap", "image_path_overlap", "exact_hash_overlap")):
        raise ValueError("DigiFace split reports identity/path/hash leakage")
    final_summary_path = ROOT / "dataset/digiface/splits_final_seed42_20261128/split_summary.json"
    final_summary = json.loads(final_summary_path.read_text(encoding="utf-8"))
    if final_summary.get("state") not in {"READY", "READY_WITH_WARNINGS"}:
        raise ValueError(f"Final DigiFace split is not ready: {final_summary.get('state')}")
    if any(final_summary.get(key) is not False for key in
           ("identity_overlap", "image_path_overlap", "exact_hash_overlap")):
        raise ValueError("Final DigiFace split reports identity/path/hash leakage")
    return {path: path.relative_to(ROOT).as_posix() for path in paths}


def _create_bundle(files: dict[Path, str], output_path: str | Path, bundle_type: str) -> dict:
    output = Path(output_path)
    output = output if output.is_absolute() else ROOT / output
    output = output.resolve()
    if ROOT.resolve() not in output.parents:
        raise ValueError("Bundle output must remain inside this training project")
    if output.exists():
        raise FileExistsError(f"Bundle already exists; refusing to overwrite: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest_name = "CODE_BUNDLE_MANIFEST.json" if bundle_type == "code" else "DIGIFACE_DATA_BUNDLE_MANIFEST.json"
    manifest = {
        "bundle_type": bundle_type,
        "project": "PBL4_ArcFace_Training",
        "created_by": "scripts/package_colab_bundle.py",
        "files": [
            {"path": relative, "bytes": path.stat().st_size, "sha256": sha256_file(path)}
            for path, relative in sorted(files.items(), key=lambda item: item[1])
        ],
        "uploaded_automatically": False,
    }
    temporary = output.with_name(f".{output.name}.staging-{uuid.uuid4().hex}")
    try:
        with zipfile.ZipFile(temporary, "x", allowZip64=True,
                             compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for path, relative in sorted(files.items(), key=lambda item: item[1]):
                method = zipfile.ZIP_STORED if path.suffix.lower() in {".onnx", ".jpg", ".jpeg", ".png"} else zipfile.ZIP_DEFLATED
                archive.write(path, relative, compress_type=method)
            archive.writestr(manifest_name, json.dumps(manifest, indent=2, ensure_ascii=False))
        if output.exists():
            raise FileExistsError(f"Bundle destination appeared while creating it: {output}")
        os.replace(temporary, output)
    except Exception:
        if temporary.exists() and temporary.parent == output.parent:
            temporary.unlink()
        raise
    return {
        "state": "BUNDLE_READY_FOR_MANUAL_STAGING",
        "bundle_type": bundle_type,
        "path": str(output),
        "file_count": len(files),
        "bytes": output.stat().st_size,
        "sha256": sha256_file(output),
        "internal_manifest": manifest_name,
        "uploaded_automatically": False,
        "data_transfer_authorized_by_this_script": False,
    }


def package_code(output_path: str | Path) -> dict:
    _acceptance()
    return _create_bundle(_code_files(), output_path, "code")


def package_dataset(output_path: str | Path) -> dict:
    return _create_bundle(_dataset_files(), output_path, "digiface_aligned_dataset")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create local, checksummed Colab bundles; never uploads or transfers data")
    parser.add_argument("--output-code", type=Path,
                        default=ROOT / "results/colab_bundles/pbl4_arcface_code.zip")
    parser.add_argument("--include-dataset", action="store_true",
                        help="Also create a separate aligned DigiFace data archive locally; does not upload it")
    parser.add_argument("--output-dataset", type=Path,
                        default=ROOT / "results/colab_bundles/digiface_aligned_dataset.zip")
    args = parser.parse_args()
    result = {"code": package_code(args.output_code)}
    if args.include_dataset:
        result["dataset"] = package_dataset(args.output_dataset)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
