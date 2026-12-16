from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from src.data.audit import IMAGE_SUFFIXES, _new_detector
from src.utils.io import write_json_atomic, write_jsonl

ROOT = Path(__file__).resolve().parents[2]


def _processed_relative_path(source_relative: Path) -> Path:
    if len(source_relative.parts) < 2:
        raise ValueError(f"Raw images must be inside an identity folder: {source_relative}")
    identity = source_relative.parts[0]
    relative_inside_identity = Path(*source_relative.parts[1:])
    safe_stem = (
        f"{relative_inside_identity.stem}__"
        f"{relative_inside_identity.suffix.lstrip('.').lower()}"
    )
    return Path(identity) / relative_inside_identity.parent / (safe_stem + ".jpg")


def align_dataset(raw_root: str | Path, processed_root: str | Path,
                  detector_path: str | Path, manifest_path: str | Path,
                  cpu_threads: int = 2, resume: bool = False,
                  progress_every: int = 100, detector_size: int = 640,
                  det_threshold: float = 0.5) -> dict:
    raw_root = Path(raw_root).resolve()
    processed_root = Path(processed_root).resolve()
    detector_path = Path(detector_path).resolve()
    manifest_path = Path(manifest_path).resolve()
    if not raw_root.is_dir():
        raise FileNotFoundError(f"Raw dataset directory does not exist: {raw_root}")
    if int(cpu_threads) < 1:
        raise ValueError("cpu_threads must be >= 1")
    if int(progress_every) < 1:
        raise ValueError("progress_every must be >= 1")
    if int(detector_size) < 32 or int(detector_size) % 32:
        raise ValueError("detector_size must be a positive multiple of 32")
    if not 0.0 < float(det_threshold) <= 1.0:
        raise ValueError("det_threshold must be in (0,1]")
    sources = sorted(path for path in raw_root.rglob("*")
                     if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
    if not sources:
        raise ValueError(f"No supported images found under {raw_root}")
    if manifest_path.exists():
        raise FileExistsError(f"Manifest exists and is preserved: {manifest_path}")

    expected_outputs = {
        _processed_relative_path(source.relative_to(raw_root)).as_posix()
        for source in sources
    }
    existing_files = []
    if processed_root.exists():
        existing_files = [path for path in processed_root.rglob("*") if path.is_file()]
        if existing_files and not resume:
            raise FileExistsError(
                f"Processed directory is not empty; pass resume=True to reuse validated crops: {processed_root}"
            )
        existing_relative = {
            path.relative_to(processed_root).as_posix() for path in existing_files
        }
        unexpected = sorted(existing_relative - expected_outputs)
        if unexpected:
            raise FileExistsError(
                f"Unexpected existing processed files are preserved: {unexpected[:5]}"
            )
    else:
        processed_root.mkdir(parents=True, exist_ok=False)

    detector = None
    face_align = None
    rows = []
    skipped = []
    reused_existing_count = 0

    def log_progress(completed: int) -> None:
        if completed % int(progress_every) == 0 or completed == len(sources):
            print(
                f"Alignment progress: {completed}/{len(sources)} inputs; "
                f"aligned={len(rows)}, skipped={len(skipped)}, reused={reused_existing_count}",
                flush=True,
            )

    for source_index, source in enumerate(sources, 1):
        source_relative = source.relative_to(raw_root)
        source_rel = source_relative.as_posix()
        identity = source_relative.parts[0]
        output_relative = _processed_relative_path(source_relative)
        destination = processed_root / output_relative
        processed_rel = output_relative.as_posix()

        if destination.exists():
            if not resume:
                raise FileExistsError(f"Refusing to overwrite processed image: {destination}")
            existing_crop = cv2.imread(str(destination), cv2.IMREAD_COLOR)
            if existing_crop is None or existing_crop.shape != (112, 112, 3):
                raise ValueError(
                    f"Existing resume crop is invalid or not 112x112; preserving it: {destination}"
                )
            rows.append({
                "identity": identity,
                "source_rel": source_rel,
                "processed_rel": processed_rel,
                "width": 112,
                "height": 112,
                "alignment": "InsightFace face_align.norm_crop; five SCRFD landmarks; image_size=112",
                "resumed_existing_output": True,
            })
            reused_existing_count += 1
            log_progress(source_index)
            continue

        image = cv2.imread(str(source), cv2.IMREAD_COLOR)
        if image is None:
            skipped.append({"source_rel": source_rel, "reason": "unreadable_image"})
            log_progress(source_index)
            continue
        if detector is None:
            detector = _new_detector(
                detector_path, cpu_threads=cpu_threads,
                input_size=(int(detector_size), int(detector_size)),
            )
            try:
                from insightface.utils import face_align as loaded_face_align
            except ImportError as exc:
                raise RuntimeError(
                    "InsightFace face_align is required for buffalo_l-compatible preprocessing"
                ) from exc
            face_align = loaded_face_align
        boxes, landmarks = detector.detect(
            image, input_size=(int(detector_size), int(detector_size)), max_num=0,
            metric="default", det_thresh=float(det_threshold),
        )
        if boxes is None or len(boxes) != 1 or landmarks is None or len(landmarks) != 1:
            count = 0 if boxes is None else len(boxes)
            skipped.append({"source_rel": source_rel,
                            "reason": "no_face" if count == 0 else "multiple_faces"})
            log_progress(source_index)
            continue
        crop = face_align.norm_crop(image, landmark=landmarks[0], image_size=112)
        if crop.shape != (112, 112, 3):
            skipped.append({"source_rel": source_rel, "reason": "invalid_aligned_crop_shape"})
            log_progress(source_index)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            skipped.append({"source_rel": source_rel, "reason": "jpeg_encode_failed"})
            log_progress(source_index)
            continue
        with destination.open("xb") as output:
            output.write(encoded.tobytes())
        rows.append({"identity": identity, "source_rel": source_rel,
                     "processed_rel": processed_rel,
                     "width": 112, "height": 112,
                     "alignment": "InsightFace face_align.norm_crop; five SCRFD landmarks; image_size=112",
                     "resumed_existing_output": False})
        log_progress(source_index)

    write_jsonl(manifest_path, rows)
    report = {"raw_root": str(raw_root), "processed_root": str(processed_root),
              "detector_path": str(detector_path), "input_count": len(sources),
              "processed_count": len(rows), "reused_existing_count": reused_existing_count,
              "newly_aligned_count": len(rows) - reused_existing_count,
              "skipped_count": len(skipped), "skipped": skipped,
              "cpu_threads": int(cpu_threads), "progress_every": int(progress_every),
              "detector_input_size": [int(detector_size), int(detector_size)],
              "detector_threshold": float(det_threshold),
              "resume_mode": bool(resume),
              "preprocessing": "BGR source, InsightFace five-point norm_crop at 112px; model inference converts BGR crop to RGB and scales [0,255] to [-1,1]."}
    write_json_atomic(manifest_path.with_suffix(".report.json"), report)
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description="Align raw images using the local Buffalo SCRFD pipeline")
    parser.add_argument("--raw", type=Path, default=ROOT / "dataset/raw")
    parser.add_argument("--processed", type=Path, default=ROOT / "dataset/processed")
    parser.add_argument("--detector", type=Path,
                        default=ROOT / "models/original/buffalo_l/det_10g.onnx")
    parser.add_argument("--manifest", type=Path, default=ROOT / "dataset/processed/manifest.jsonl")
    parser.add_argument("--cpu-threads", type=int, default=2,
                        help="Bound ONNX Runtime CPU threads; default 2 for laptop safety")
    parser.add_argument("--resume", action="store_true",
                        help="Continue a partial run, reusing only expected 112x112 crops")
    parser.add_argument("--progress-every", type=int, default=100,
                        help="Print progress every N source images")
    parser.add_argument("--detector-size", type=int, default=640,
                        help="Square SCRFD input size; default 640 for general images")
    parser.add_argument("--det-threshold", type=float, default=0.5,
                        help="SCRFD confidence threshold")
    args = parser.parse_args()
    result = align_dataset(args.raw, args.processed, args.detector, args.manifest,
                           cpu_threads=args.cpu_threads, resume=args.resume,
                           progress_every=args.progress_every,
                           detector_size=args.detector_size,
                           det_threshold=args.det_threshold)
    print(json.dumps({key: result[key] for key in (
        "processed_count", "skipped_count", "skipped")}, ensure_ascii=False, indent=2))
    return 1 if result["skipped_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
