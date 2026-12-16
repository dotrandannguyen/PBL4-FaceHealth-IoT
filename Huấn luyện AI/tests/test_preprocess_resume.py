from pathlib import Path

import cv2
import numpy as np
import pytest

from src.data.preprocess import align_dataset
from src.utils.io import read_jsonl


class _OneFaceDetector:
    def __init__(self):
        self.calls = 0

    def detect(self, image, **kwargs):
        self.calls += 1
        boxes = np.asarray([[1, 1, 20, 20, 0.99]], dtype=np.float32)
        landmarks = np.asarray([[[3, 5], [16, 5], [10, 10], [5, 16], [15, 16]]], dtype=np.float32)
        return boxes, landmarks


def _write_source(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    assert cv2.imwrite(str(path), np.full((32, 32, 3), color, dtype=np.uint8))


def test_resume_reuses_valid_112_crop_and_aligns_missing_image(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    manifest = tmp_path / "manifest.jsonl"
    identity = "person_00001"
    _write_source(raw / identity / "img_0000.png", (10, 20, 30))
    _write_source(raw / identity / "img_0001.png", (30, 20, 10))

    existing_crop = processed / identity / "img_0000__png.jpg"
    existing_crop.parent.mkdir(parents=True)
    assert cv2.imwrite(str(existing_crop), np.full((112, 112, 3), 77, dtype=np.uint8))
    original_bytes = existing_crop.read_bytes()

    detector = _OneFaceDetector()
    monkeypatch.setattr("src.data.preprocess._new_detector",
                        lambda path, cpu_threads=2, input_size=(640, 640): detector)
    from insightface.utils import face_align
    monkeypatch.setattr(
        face_align, "norm_crop",
        lambda image, landmark, image_size: np.full((112, 112, 3), 88, dtype=np.uint8),
    )

    report = align_dataset(raw, processed, tmp_path / "detector.onnx", manifest,
                           cpu_threads=1, resume=True)

    assert report["input_count"] == 2
    assert report["processed_count"] == 2
    assert report["reused_existing_count"] == 1
    assert report["newly_aligned_count"] == 1
    assert report["skipped_count"] == 0
    assert detector.calls == 1
    assert existing_crop.read_bytes() == original_bytes
    aligned = cv2.imread(str(processed / identity / "img_0001__png.jpg"))
    assert aligned.shape == (112, 112, 3)
    rows = read_jsonl(manifest)
    assert len(rows) == 2
    assert {row["identity"] for row in rows} == {identity}
    assert {row["width"] for row in rows} == {112}
    assert {row["height"] for row in rows} == {112}
    assert sum(row["resumed_existing_output"] for row in rows) == 1


def test_resume_refuses_and_preserves_unexpected_existing_file(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    _write_source(raw / "person_00001" / "img_0000.png", (10, 20, 30))
    processed.mkdir()
    unexpected = processed / "keep-me.bin"
    unexpected.write_bytes(b"preserve")

    with pytest.raises(FileExistsError, match="Unexpected existing processed files"):
        align_dataset(raw, processed, tmp_path / "detector.onnx",
                      tmp_path / "manifest.jsonl", resume=True)
    assert unexpected.read_bytes() == b"preserve"


def test_resume_refuses_and_preserves_wrong_size_crop(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    _write_source(raw / "person_00001" / "img_0000.png", (10, 20, 30))
    crop = processed / "person_00001" / "img_0000__png.jpg"
    crop.parent.mkdir(parents=True)
    assert cv2.imwrite(str(crop), np.zeros((64, 64, 3), dtype=np.uint8))
    original_bytes = crop.read_bytes()

    with pytest.raises(ValueError, match="not 112x112"):
        align_dataset(raw, processed, tmp_path / "detector.onnx",
                      tmp_path / "manifest.jsonl", resume=True)
    assert crop.read_bytes() == original_bytes


def test_non_resume_mode_preserves_nonempty_processed_directory(tmp_path):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    _write_source(raw / "person_00001" / "img_0000.png", (10, 20, 30))
    processed.mkdir()
    marker = processed / "sentinel.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError, match="pass resume=True"):
        align_dataset(raw, processed, tmp_path / "detector.onnx",
                      tmp_path / "manifest.jsonl")
    assert marker.read_text(encoding="utf-8") == "keep"