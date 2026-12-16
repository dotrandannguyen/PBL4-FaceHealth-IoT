from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def perceptual_hash(image: np.ndarray) -> int:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    resized = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    low = cv2.dct(resized)[:8, :8]
    median = float(np.median(low.reshape(-1)[1:]))
    bits = (low > median).reshape(-1)
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def _new_detector(path: Path, cpu_threads: int = 2,
                   input_size: tuple[int, int] = (640, 640)):
    if not path.is_file():
        raise FileNotFoundError(f"No local SCRFD detector at {path}; automatic downloads are disabled")
    if int(cpu_threads) < 1:
        raise ValueError("cpu_threads must be >= 1")
    input_size = tuple(map(int, input_size))
    if len(input_size) != 2 or any(value < 32 or value % 32 for value in input_size):
        raise ValueError("SCRFD input dimensions must be positive multiples of 32")
    try:
        import onnxruntime as ort
        from insightface.model_zoo import get_model
    except ImportError as exc:
        raise RuntimeError("Face-count audit needs InsightFace and ONNX Runtime installed") from exc
    session_options = ort.SessionOptions()
    session_options.intra_op_num_threads = int(cpu_threads)
    session_options.inter_op_num_threads = 1
    session_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    session_options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session_options.add_session_config_entry("session.inter_op.allow_spinning", "0")
    detector = get_model(
        str(path), providers=["CPUExecutionProvider"], sess_options=session_options
    )
    detector.prepare(ctx_id=-1, input_size=input_size)
    return detector


def audit_dataset(raw_root: str | Path, detector_path: str | Path | None = None,
                  min_face_pixels: int = 80, blur_threshold: float = 20.0,
                  dark_threshold: float = 40.0, max_near_pairs: int = 2_000_000) -> dict:
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Raw dataset directory does not exist: {root}")
    detector = _new_detector(Path(detector_path).resolve()) if detector_path else None
    files = sorted(path for path in root.rglob("*")
                   if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
    identities = sorted(path.name for path in root.iterdir() if path.is_dir())
    exact = defaultdict(list)
    phashes = []
    records = []
    counts = Counter()
    for path in files:
        relative = path.relative_to(root).as_posix()
        identity = relative.split("/")[0]
        counts[identity] += 1
        row = {"path": relative, "identity": identity, "readable": False,
               "width": None, "height": None, "sha256": None,
               "exact_duplicate_of": None, "phash": None, "near_duplicate_of": None,
               "face_count": None, "face_min_dimension_px": None,
               "blur_variance": None, "brightness_mean": None, "warnings": []}
        try:
            image = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if image is None or image.size == 0:
                row["warnings"].append("unreadable_image")
                records.append(row)
                continue
            row["readable"] = True
            row["height"], row["width"] = map(int, image.shape[:2])
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            row["sha256"] = digest
            if exact[digest]:
                row["exact_duplicate_of"] = exact[digest][0]
                row["warnings"].append("exact_duplicate")
            exact[digest].append(relative)
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            row["brightness_mean"] = float(gray.mean())
            row["blur_variance"] = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if row["blur_variance"] < blur_threshold:
                row["warnings"].append("blurry_image")
            if row["brightness_mean"] < dark_threshold:
                row["warnings"].append("too_dark")
            if row["brightness_mean"] > 225.0:
                row["warnings"].append("too_bright")
            if detector is not None:
                boxes, _ = detector.detect(image, input_size=(640, 640), max_num=0,
                                           metric="default", det_thresh=0.5)
                count = 0 if boxes is None else len(boxes)
                row["face_count"] = int(count)
                if count != 1:
                    row["warnings"].append("no_face" if count == 0 else "multiple_faces")
                else:
                    face_w = max(0.0, float(boxes[0][2] - boxes[0][0]))
                    face_h = max(0.0, float(boxes[0][3] - boxes[0][1]))
                    row["face_min_dimension_px"] = float(min(face_w, face_h))
                    if row["face_min_dimension_px"] < min_face_pixels:
                        row["warnings"].append("face_too_small")
            else:
                row["warnings"].append("face_count_not_checked_no_detector")
            row["phash"] = f"{perceptual_hash(image):016x}"
            phashes.append((relative, perceptual_hash(image)))
        except Exception as exc:
            row["warnings"].append(f"inspection_error:{type(exc).__name__}")
        records.append(row)

    comparisons = 0
    near_pairs = []
    truncated = False
    for left in range(len(phashes)):
        for right in range(left + 1, len(phashes)):
            if comparisons >= max_near_pairs:
                truncated = True
                break
            comparisons += 1
            a_path, a_hash = phashes[left]
            b_path, b_hash = phashes[right]
            if (a_hash ^ b_hash).bit_count() <= 5:
                near_pairs.append({"path_a": a_path, "path_b": b_path,
                                   "hamming_distance": (a_hash ^ b_hash).bit_count()})
        if truncated:
            break
    for pair in near_pairs:
        row = next((item for item in records if item["path"] == pair["path_b"]), None)
        if row is not None and "exact_duplicate" not in row["warnings"]:
            row["near_duplicate_of"] = pair["path_a"]
            row["warnings"].append("near_duplicate")
    warnings = []
    if not files:
        warnings.append("empty_dataset_no_samples_found")
    if len(identities) < 2:
        warnings.append("fewer_than_two_identity_directories")
    if any(counts[name] < 5 for name in identities):
        warnings.append("one_or_more_identities_have_fewer_than_five_images")
    if truncated:
        warnings.append("near_duplicate_pair_scan_capped")
    return {
        "dataset_root": str(root),
        "detector_used": str(Path(detector_path).resolve()) if detector_path else None,
        "face_count_checked": detector is not None,
        "identity_count": len(identities),
        "image_count": len(files),
        "readable_image_count": sum(bool(item["readable"]) for item in records),
        "unreadable_image_count": sum(not item["readable"] for item in records),
        "image_count_per_identity": {name: int(counts[name]) for name in identities},
        "exact_duplicate_groups": [paths for paths in exact.values() if len(paths) > 1],
        "near_duplicate_pairs": near_pairs,
        "near_duplicate_pairs_checked": comparisons,
        "near_duplicate_scan_truncated": truncated,
        "warnings": warnings,
        "images": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect raw face folders without deleting images")
    parser.add_argument("--raw", type=Path, default=ROOT / "dataset/raw")
    parser.add_argument("--detector", type=Path, default=None,
                        help="Optional local SCRFD ONNX; no model is downloaded automatically")
    parser.add_argument("--output", type=Path, default=ROOT / "results/metrics/dataset_audit.json")
    parser.add_argument("--csv", type=Path, default=ROOT / "results/metrics/dataset_audit.csv")
    args = parser.parse_args()
    report = audit_dataset(args.raw, args.detector)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    from src.utils.io import write_csv
    write_csv(args.csv, report["images"])
    print(json.dumps({key: report[key] for key in (
        "identity_count", "image_count", "readable_image_count",
        "unreadable_image_count", "exact_duplicate_groups",
        "near_duplicate_pairs", "warnings")}, indent=2, ensure_ascii=False))
    return 1 if report["unreadable_image_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
