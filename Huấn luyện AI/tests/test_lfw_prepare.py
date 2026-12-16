import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
from PIL import Image

from src.data.lfw import (
    extract_verified_archive, prepare_pseudonymous_lfw, sha256_file,
    verify_archive,
)
from src.data.lfw_split import make_lfw_splits
from src.utils.io import read_jsonl, write_jsonl


@pytest.fixture(autouse=True)
def _keep_lfw_path_guard_inside_test_root(tmp_path, monkeypatch):
    # Production paths remain confined to the project; tests use an isolated root.
    monkeypatch.setattr("src.data.lfw.ROOT", tmp_path)


def _jpeg_bytes(color):
    buffer = io.BytesIO()
    Image.new("RGB", (24, 24), color).save(buffer, format="JPEG")
    return buffer.getvalue()


def _make_tar(path, entries):
    with tarfile.open(path, "w:gz") as archive:
        for name, payload, is_dir in entries:
            item = tarfile.TarInfo(name)
            if is_dir:
                item.type = tarfile.DIRTYPE
                archive.addfile(item)
            else:
                item.size = len(payload)
                archive.addfile(item, io.BytesIO(payload))


def test_archive_verification_preserves_bad_existing_file(tmp_path):
    archive = tmp_path / "lfw.tgz"
    archive.write_bytes(b"not the LFW archive")
    before = archive.read_bytes()
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_archive(archive, "0" * 64)
    assert archive.read_bytes() == before


def test_safe_extract_and_pseudonymized_copy_records_bad_images(tmp_path):
    source = tmp_path / "source.tgz"
    entries = [
        ("lfw_funneled/", b"", True),
        ("lfw_funneled/Full Public Name/", b"", True),
        ("lfw_funneled/Full Public Name/Full_Public_Name_0001.jpg", _jpeg_bytes((20, 40, 60)), False),
        ("lfw_funneled/Another Name/", b"", True),
        ("lfw_funneled/Another Name/Another_Name_0001.jpg", b"bad-image", False),
    ]
    _make_tar(source, entries)
    digest = sha256_file(source)
    extracted = extract_verified_archive(source, tmp_path / "extracted", digest)
    assert extracted["image_file_count"] == 2
    prepared = prepare_pseudonymous_lfw(
        extracted["source_root"], tmp_path / "prepared", digest)
    assert prepared["image_count_found"] == 2
    assert prepared["readable_image_count_copied"] == 1
    assert prepared["unreadable_image_count_marked"] == 1
    assert (tmp_path / "extracted/lfw_funneled/Full Public Name/Full_Public_Name_0001.jpg").is_file()
    manifest = read_jsonl(tmp_path / "prepared/raw_manifest.jsonl")
    good = next(row for row in manifest if row["status"] == "readable")
    assert good["path"].startswith("person_")
    assert "Full Public Name" not in good["path"]
    assert (tmp_path / "prepared/raw" / good["path"]).is_file()


def test_safe_extract_rejects_path_traversal(tmp_path):
    archive = tmp_path / "malicious.tgz"
    _make_tar(archive, [("lfw_funneled/../escape.jpg", _jpeg_bytes((0, 0, 0)), False)])
    destination = tmp_path / "extract"
    with pytest.raises(ValueError, match="Unsafe archive path"):
        extract_verified_archive(archive, destination, sha256_file(archive))
    assert not (tmp_path / "escape.jpg").exists()
    assert not destination.exists()


def _small_manifest(root):
    raw_rows, processed_rows = [], []
    processed_root = root / "processed"
    for identity_num in range(6):
        identity = f"person_{identity_num:05d}"
        image_count = 2 if identity_num < 4 else 1
        for image_num in range(image_count):
            source_rel = f"{identity}/img_{image_num:04d}.jpg"
            content = f"unique-{identity_num}-{image_num}".encode()
            digest = hashlib.sha256(content).hexdigest()
            raw_rows.append({"identity": identity, "path": source_rel,
                             "status": "readable", "sha256": digest})
            processed_rel = f"{identity}/img_{image_num:04d}.jpg"
            destination = processed_root / processed_rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            processed_rows.append({"identity": identity, "source_rel": source_rel,
                                   "processed_rel": processed_rel})
    raw_manifest = root / "raw_manifest.jsonl"
    processed_manifest = root / "processed_manifest.jsonl"
    write_jsonl(raw_manifest, raw_rows)
    write_jsonl(processed_manifest, processed_rows)
    return processed_manifest, raw_manifest, processed_root


def test_lfw_split_is_identity_disjoint_and_repeatable_without_sessions(tmp_path):
    processed_manifest, raw_manifest, processed_root = _small_manifest(tmp_path)
    kwargs = dict(train_identities=2, validation_known_identities=1,
                  test_known_identities=1, unknown_identities_per_split=1,
                  seed=1729, train_images_per_identity=2)
    one = make_lfw_splits(processed_manifest, raw_manifest, processed_root,
                          tmp_path / "splits_one", **kwargs)
    make_lfw_splits(processed_manifest, raw_manifest, processed_root,
                    tmp_path / "splits_two", **kwargs)
    assert one["state"] == "READY_WITH_WARNINGS"
    assert one["session_metadata_available"] is False
    assert one["identity_overlap"] is False
    assert one["exact_hash_overlap"] is False
    assert (tmp_path / "splits_one/train.jsonl").read_bytes() == (
        tmp_path / "splits_two/train.jsonl").read_bytes()
    validation = read_jsonl(tmp_path / "splits_one/validation.jsonl")
    test = read_jsonl(tmp_path / "splits_one/test.jsonl")
    assert {row["role"] for row in validation} == {"gallery", "probe", "unknown_probe"}
    assert {row["role"] for row in test} == {"gallery", "probe", "unknown_probe"}
    assert all("session_id" not in row for row in validation + test)
    known = {row["identity"] for row in validation if row["role"] == "gallery"}
    unknown = {row["identity"] for row in validation if row["role"] == "unknown_probe"}
    assert not known & unknown

from src.data.dataset import IdentityImageDataset
from src.utils.io import write_jsonl

def test_valid_existing_archive_is_reused_without_network(tmp_path):
    from src.data.lfw import download_archive
    archive = tmp_path/"existing.tgz"
    archive.write_bytes(b"verified-fixture")
    info = download_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest(),
                            url="https://invalid.example/should-not-be-requested")
    assert info["reused_existing"] is True
    assert info["downloaded"] is False


def test_dataset_rejects_changed_aligned_image_when_hash_is_pinned(tmp_path):
    image_root = tmp_path/"aligned"
    rows = []
    for index, identity in enumerate(("person_a", "person_b")):
        path = image_root/identity/"img.jpg"
        path.parent.mkdir(parents=True)
        Image.new("RGB", (112, 112), (index*50, 30, 80)).save(path)
        rows.append({"identity": identity, "path": f"{identity}/img.jpg",
                     "processed_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = tmp_path/"train.jsonl"
    write_jsonl(manifest, rows)
    IdentityImageDataset(manifest, image_root, {"person_a": 0, "person_b": 1})
    (image_root/"person_a/img.jpg").write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        IdentityImageDataset(manifest, image_root, {"person_a": 0, "person_b": 1})
