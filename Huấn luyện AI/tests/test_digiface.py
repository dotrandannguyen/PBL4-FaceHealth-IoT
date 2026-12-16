from __future__ import annotations

import io
import random
import stat
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from src.data.digiface import (
    HttpRangeReader, _index_archive, _safe_member_name, prepare_digiface_subset,
)


def _png_bytes(seed: int) -> bytes:
    randomizer = random.Random(seed)
    pixels = bytes(randomizer.randrange(256) for _ in range(112 * 112 * 3))
    image = Image.frombytes("RGB", (112, 112), pixels)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _fixture_zip(path: Path, identity_count: int = 120, images_per_identity: int = 2,
                 layout: str = "legacy") -> bytes:
    if layout not in {"legacy", "numeric"}:
        raise ValueError(f"Unsupported fixture layout: {layout}")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for identity in range(identity_count):
            for image_index in range(images_per_identity):
                if layout == "numeric":
                    member = f"{identity}/{image_index}.png"
                else:
                    member = f"subjects_0-1999_72_imgs/subj_id_{identity}/{image_index}.png"
                zf.writestr(member, _png_bytes(identity * 100 + image_index))
    return path.read_bytes()


class _RangeServer:
    def __init__(self, payload: bytes):
        self.payload = payload
        self.range_bytes = 0
        self.non_range_requests = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.payload)))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("ETag", '"test-fixture"')
                self.end_headers()

            def do_GET(self):
                header = self.headers.get("Range", "")
                if not header.startswith("bytes="):
                    outer.non_range_requests += 1
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(outer.payload)))
                    self.end_headers()
                    self.wfile.write(outer.payload)
                    return
                start_text, end_text = header[6:].split("-", 1)
                start, end = int(start_text), int(end_text)
                if self.headers.get("If-Match") != '"test-fixture"':
                    self.send_error(412)
                    return
                if start < 0 or end >= len(outer.payload) or end < start:
                    self.send_error(416)
                    return
                chunk = outer.payload[start:end + 1]
                outer.range_bytes += len(chunk)
                self.send_response(206)
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(outer.payload)}")
                self.send_header("ETag", '"test-fixture"')
                self.end_headers()
                self.wfile.write(chunk)

            def log_message(self, fmt, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/archive.zip"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


def test_digiface_license_gate_stops_before_any_network_or_output(tmp_path, monkeypatch):
    def unexpected_reader(*args, **kwargs):
        raise AssertionError("Network must not be used before R-UDA confirmation")

    monkeypatch.setattr("src.data.digiface.HttpRangeReader", unexpected_reader)
    with pytest.raises(PermissionError, match="R-UDA"):
        prepare_digiface_subset(
            tmp_path / "selected", identity_count=100,
            confirm_ruda_noncommercial=False, project_root=tmp_path,
        )
    assert not (tmp_path / "selected").exists()


@pytest.mark.parametrize("layout", ["legacy", "numeric"])
def test_remote_zip_prepares_only_selected_identity_subset_and_keeps_provenance(tmp_path, layout):
    archive = tmp_path / "fixture.zip"
    payload = _fixture_zip(archive, layout=layout)
    server = _RangeServer(payload)
    try:
        result = prepare_digiface_subset(
            target=tmp_path / "selected", identity_count=100, seed=1729,
            confirm_ruda_noncommercial=True, url=server.url,
            max_range_bytes=32 * 1024 ** 2, reserve_bytes=0,
            expected_images_per_identity=2, block_size=32 * 1024,
            cache_blocks=16, project_root=tmp_path,
        )
    finally:
        server.close()

    assert result["requested_identity_count"] == 100
    assert result["readable_images_copied"] == 200
    assert result["identity_count_with_at_least_two_readable_images"] == 100
    assert result["source"]["whole_archive_saved_locally"] is False
    assert result["source"]["range_requests"] > 0
    assert result["source"]["range_bytes_received"] == server.range_bytes
    assert server.non_range_requests == 0
    assert server.range_bytes < len(payload)
    assert not (tmp_path / "selected" / "archive.zip").exists()
    assert len(list((tmp_path / "selected" / "raw").rglob("*.png"))) == 200
    assert len(result["selected_source_identity_numbers"]) == 100
    assert len(set(result["selected_source_identity_numbers"])) == 100

    import json
    from src.utils.io import read_jsonl

    identity_map = json.loads((tmp_path / "selected" / "identity_map.json").read_text())
    manifest = read_jsonl(tmp_path / "selected" / "raw_manifest.jsonl")
    assert len(manifest) == 200
    for row in manifest:
        parsed = _safe_member_name(row["source_rel"])
        assert parsed is not None
        assert identity_map[row["identity"]]["source_identity_directory"] == parsed[0]
        assert identity_map[row["identity"]]["source_identity_number"] == parsed[1]
        assert row["source_image_index"] == parsed[2]
        assert parsed[2] in {0, 1}



@pytest.mark.parametrize(
    "member_name",
    [
        "../subj_id_1/0.png",
        "0/../1.png",
        "0//1.png",
        "0/./1.png",
        "/0/0.png",
        "C:/0/0.png",
        "0/not-an-index.png",
        "0/72.png",
    ],
)
def test_zip_member_parser_rejects_unsafe_or_invalid_paths(member_name):
    with pytest.raises(ValueError):
        _safe_member_name(member_name)


def test_numeric_and_legacy_names_extract_identity_from_folder_and_image_index_from_file():
    assert _safe_member_name("0/0.png") == ("0", 0, 0)
    assert _safe_member_name("1999/71.png") == ("1999", 1999, 71)
    assert _safe_member_name("subjects_0-1999_72_imgs/subj_id_42/7.png") == (
        "subj_id_42", 42, 7
    )


def test_index_rejects_two_source_folder_aliases_for_one_identity(tmp_path):
    archive = tmp_path / "identity_alias.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("0/0.png", b"x")
        zf.writestr("subj_id_0/1.png", b"y")
    with zipfile.ZipFile(archive) as zf:
        with pytest.raises(ValueError, match="Multiple ZIP directories"):
            _index_archive(zf)


def test_index_rejects_duplicate_numeric_image_index(tmp_path):
    archive = tmp_path / "duplicate_image_index.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("0/1.png", b"x")
        zf.writestr("0/01.png", b"y")
    with zipfile.ZipFile(archive) as zf:
        with pytest.raises(ValueError, match="Duplicate numeric image index"):
            _index_archive(zf)


def test_index_rejects_symlink_and_special_zip_entries(tmp_path):
    archive = tmp_path / "symlink.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        item = zipfile.ZipInfo("0/0.png")
        item.create_system = 3
        item.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(item, b"target")
    with zipfile.ZipFile(archive) as zf:
        with pytest.raises(ValueError, match="Symbolic link"):
            _index_archive(zf)


def test_corrupt_zip_is_rejected_before_member_access():
    with pytest.raises(zipfile.BadZipFile):
        zipfile.ZipFile(io.BytesIO(b"not a zip archive"))

def test_digiface_zip_member_paths_reject_traversal(tmp_path):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../subj_id_1/0.png", b"not an image")
    with zipfile.ZipFile(archive, "r") as zf:
        with pytest.raises(ValueError, match="Unsafe ZIP member path"):
            _index_archive(zf)


def test_range_reader_uses_byte_ranges_and_never_fetches_full_file():
    payload = b"x" * 4096
    server = _RangeServer(payload)
    try:
        reader = HttpRangeReader(
            server.url, max_range_bytes=8192,
            block_size=1024, cache_blocks=1,
        )
        reader.seek(127)
        assert reader.read(32) == payload[127:159]
        assert server.range_bytes == 1024
        assert server.non_range_requests == 0
        reader.close()
    finally:
        server.close()

def test_identity_split_can_describe_digiface_and_cap_eval_probes(tmp_path, monkeypatch):
    import hashlib
    import json

    from src.data.lfw_split import make_lfw_splits
    from src.utils.io import read_jsonl, write_jsonl

    monkeypatch.setattr("src.data.lfw.ROOT", tmp_path)
    raw_rows = []
    processed_rows = []
    processed_root = tmp_path / "processed"
    for identity_index in range(6):
        identity = f"person_{identity_index:05d}"
        for image_index in range(3):
            relative = f"{identity}/img_{image_index:02d}.png"
            payload = _png_bytes(identity_index * 100 + image_index)
            image_path = processed_root / relative
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            raw_rows.append({
                "identity": identity, "path": relative, "source_rel": relative,
                "status": "readable", "sha256": digest,
            })
            processed_rows.append({
                "identity": identity, "source_rel": relative, "processed_rel": relative,
            })

    raw_manifest = tmp_path / "raw_manifest.jsonl"
    processed_manifest = tmp_path / "processed_manifest.jsonl"
    write_jsonl(raw_manifest, raw_rows)
    write_jsonl(processed_manifest, processed_rows)
    output = tmp_path / "splits"
    summary = make_lfw_splits(
        processed_manifest, raw_manifest, processed_root, output,
        train_identities=2, validation_known_identities=1,
        test_known_identities=1, unknown_identities_per_split=1,
        seed=1729, evaluation_images_per_identity=2,
        dataset_name="DigiFace-1M synthetic-only exploratory experiment",
        limitations=["synthetic-to-synthetic only"],
    )

    assert summary["dataset"].startswith("DigiFace-1M")
    assert summary["limitations"] == ["synthetic-to-synthetic only"]
    assert summary["identity_overlap"] is False
    assert summary["image_path_overlap"] is False
    assert summary["exact_hash_overlap"] is False
    validation = read_jsonl(output / "validation.jsonl")
    test = read_jsonl(output / "test.jsonl")
    assert sum(row["role"] == "gallery" for row in validation) == 1
    assert sum(row["role"] == "probe" for row in validation) == 1
    assert sum(row["role"] == "unknown_probe" for row in validation) == 2
    assert sum(row["role"] == "gallery" for row in test) == 1
    assert sum(row["role"] == "probe" for row in test) == 1
    assert sum(row["role"] == "unknown_probe" for row in test) == 2
    train_ids = {row["identity"] for row in read_jsonl(output / "train.jsonl")}
    validation_ids = {row["identity"] for row in validation}
    test_ids = {row["identity"] for row in test}
    assert not (train_ids & validation_ids or train_ids & test_ids or validation_ids & test_ids)
