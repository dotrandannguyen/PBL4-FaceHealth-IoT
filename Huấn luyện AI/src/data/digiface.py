from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import re
import shutil
import stat
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections import OrderedDict, defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath

from PIL import Image, UnidentifiedImageError

from src.utils.io import write_json_atomic, write_jsonl

ROOT = Path(__file__).resolve().parents[2]
DIGIFACE_PART_P1_72_URL = (
    "https://facesyntheticspubwedata.z6.web.core.windows.net/"
    "wacv-2023/subjects_0-1999_72_imgs.zip"
)
R_UDA_URL = "https://github.com/microsoft/DigiFace1M/blob/main/LICENSE"
EXPECTED_IMAGES_PER_IDENTITY = 72
DEFAULT_RANGE_BUDGET = 1024 ** 3
DEFAULT_RESERVE_BYTES = 4 * 1024 ** 3
MAX_IMAGE_BYTES = 20 * 1024 ** 2
_LEGACY_IDENTITY_RE = re.compile(r"^subj_id_(\d+)$")
_NUMERIC_IDENTITY_RE = re.compile(r"^(\d+)$")
_IMAGE_FILENAME_RE = re.compile(r"^(\d+)\.png$", re.IGNORECASE)


class RangeAccessError(RuntimeError):
    pass


class RangeBudgetExceeded(RangeAccessError):
    pass


def _project_path(value: str | Path, project_root: str | Path = ROOT) -> Path:
    root = Path(project_root).resolve()
    path = Path(value)
    path = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"Path must stay inside the training project: {path}")
    return path


class HttpRangeReader:
    """Read a remote ZIP using bounded HTTP byte ranges; never fetch the whole object."""

    def __init__(self, url: str, max_range_bytes: int = DEFAULT_RANGE_BUDGET,
                 block_size: int = 1024 ** 2, cache_blocks: int = 8, timeout: int = 30):
        self.url = url
        self.timeout = timeout
        self.block_size = int(block_size)
        self.cache_blocks = int(cache_blocks)
        self.max_range_bytes = int(max_range_bytes)
        if self.block_size <= 0 or self.cache_blocks <= 0 or self.max_range_bytes <= 0:
            raise ValueError("Range block, cache and byte budget must be positive")
        request = urllib.request.Request(
            url, method="HEAD",
            headers={"User-Agent": "PBL4-ArcFace-Training/1.0",
                     "Accept-Encoding": "identity"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                self.size = int(response.headers.get("Content-Length", "0"))
                self.etag = response.headers.get("ETag")
                self.last_modified = response.headers.get("Last-Modified")
                accepts = response.headers.get("Accept-Ranges", "").lower()
                self.final_url = response.geturl()
        except Exception as exc:
            raise RangeAccessError(f"Official source HEAD request failed: {exc}") from exc
        if self.size <= 0 or "bytes" not in accepts:
            raise RangeAccessError(
                "Official source must provide Content-Length and Accept-Ranges: bytes; "
                "refusing a full or unbounded download"
            )
        initial_host = urllib.parse.urlparse(url).hostname
        final_host = urllib.parse.urlparse(self.final_url).hostname
        if initial_host != final_host:
            raise RangeAccessError(f"Unexpected redirect away from official source host: {self.final_url}")
        self.position = 0
        self.bytes_received = 0
        self.range_requests = 0
        self._cache: OrderedDict[int, bytes] = OrderedDict()
        self._closed = False

    def readable(self) -> bool:
        return not self._closed

    def seekable(self) -> bool:
        return not self._closed

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        if self._closed:
            raise ValueError("I/O operation on closed range reader")
        if whence == 0:
            position = offset
        elif whence == 1:
            position = self.position + offset
        elif whence == 2:
            position = self.size + offset
        else:
            raise ValueError(f"Invalid seek mode: {whence}")
        if position < 0:
            raise ValueError("Negative seek position")
        self.position = position
        return position

    def _block(self, block_index: int) -> bytes:
        cached = self._cache.get(block_index)
        if cached is not None:
            self._cache.move_to_end(block_index)
            return cached
        start = block_index * self.block_size
        end = min(self.size, start + self.block_size) - 1
        expected = end - start + 1
        if self.bytes_received + expected > self.max_range_bytes:
            raise RangeBudgetExceeded(
                f"HTTP range budget {self.max_range_bytes} bytes would be exceeded"
            )
        headers = {
            "User-Agent": "PBL4-ArcFace-Training/1.0",
            "Accept-Encoding": "identity",
            "Range": f"bytes={start}-{end}",
        }
        if self.etag:
            headers["If-Match"] = self.etag
        request = urllib.request.Request(self.url, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout)
        except Exception as exc:
            raise RangeAccessError(f"HTTP range request failed at {start}-{end}: {exc}") from exc
        with response:
            if response.getcode() != 206:
                raise RangeAccessError(
                    f"Server did not honor byte range at {start}-{end} "
                    f"(HTTP {response.getcode()}); no full-file fallback is allowed"
                )
            if urllib.parse.urlparse(response.geturl()).hostname != urllib.parse.urlparse(self.url).hostname:
                raise RangeAccessError("HTTP range request redirected away from the official source host")
            content_range = response.headers.get("Content-Range", "")
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range.strip())
            if not match or tuple(map(int, match.groups())) != (start, end, self.size):
                raise RangeAccessError(f"Invalid Content-Range response: {content_range!r}")
            payload = response.read(expected + 1)
        if len(payload) != expected:
            raise RangeAccessError(
                f"Short or oversized range response at {start}-{end}: {len(payload)} bytes"
            )
        self.bytes_received += len(payload)
        self.range_requests += 1
        self._cache[block_index] = payload
        self._cache.move_to_end(block_index)
        while len(self._cache) > self.cache_blocks:
            self._cache.popitem(last=False)
        return payload

    def read(self, size: int = -1) -> bytes:
        if self._closed:
            raise ValueError("I/O operation on closed range reader")
        if size is None or size < 0:
            size = self.size - self.position
        size = min(size, max(0, self.size - self.position))
        if size == 0:
            return b""
        if size > 64 * 1024 ** 2:
            raise RangeAccessError(f"Unbounded ZIP read rejected ({size} bytes requested)")
        chunks = bytearray()
        remaining = size
        while remaining:
            block_index = self.position // self.block_size
            block = self._block(block_index)
            offset = self.position - block_index * self.block_size
            count = min(remaining, len(block) - offset)
            if count <= 0:
                break
            chunks.extend(block[offset:offset + count])
            self.position += count
            remaining -= count
        return bytes(chunks)

    def close(self) -> None:
        self._cache.clear()
        self._closed = True


def _safe_member_name(name: str) -> tuple[str, int, int] | None:
    """Return (identity directory, numeric identity, numeric image index).

    Accept both the published P1 layout (``0/0.png``) and the legacy
    ``.../subj_id_0/0.png`` layout used by existing local fixtures/data.
    """
    if not name or "\\" in name or "\x00" in name:
        raise ValueError(f"Unsafe ZIP member path: {name!r}")
    is_directory = name.endswith("/")
    raw_path = name[:-1] if is_directory else name
    raw_parts = raw_path.split("/")
    if (not raw_path or any(part in ("", ".", "..") for part in raw_parts)
            or any(":" in part or part.endswith((" ", ".")) for part in raw_parts)):
        raise ValueError(f"Unsafe ZIP member path: {name!r}")

    path = PurePosixPath(name)
    windows_path = PureWindowsPath(name)
    if path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise ValueError(f"Unsafe ZIP member path: {name!r}")

    identity_parts = []
    for index, part in enumerate(raw_parts):
        match = _LEGACY_IDENTITY_RE.fullmatch(part)
        if match:
            identity_parts.append((index, part, int(match.group(1))))
            continue
        match = _NUMERIC_IDENTITY_RE.fullmatch(part)
        if match:
            identity_parts.append((index, part, int(match.group(1))))

    if is_directory and not identity_parts:
        return None
    if len(identity_parts) != 1:
        raise ValueError(f"Expected exactly one identity directory in ZIP member: {name!r}")
    identity_position, identity_directory, identity_number = identity_parts[0]
    if is_directory:
        return None
    if identity_position != len(raw_parts) - 2:
        raise ValueError(f"Expected a flat PNG inside one identity folder: {name!r}")

    image_match = _IMAGE_FILENAME_RE.fullmatch(raw_parts[-1])
    if not image_match:
        raise ValueError(f"Expected a numeric PNG filename: {name!r}")
    image_number = int(image_match.group(1))
    if not 0 <= image_number < EXPECTED_IMAGES_PER_IDENTITY:
        raise ValueError(
            f"Image index must be in [0, {EXPECTED_IMAGES_PER_IDENTITY - 1}]: {name!r}"
        )
    return identity_directory, identity_number, image_number


def _index_archive(zf: zipfile.ZipFile) -> dict[int, list[zipfile.ZipInfo]]:
    seen_paths: set[str] = set()
    images: dict[int, list[zipfile.ZipInfo]] = defaultdict(list)
    source_directory_by_id: dict[int, str] = {}
    image_indices_by_id: dict[int, set[int]] = defaultdict(set)
    if len(zf.infolist()) > 250_000:
        raise ValueError("Unexpectedly many DigiFace-1M archive entries")
    for info in zf.infolist():
        parsed = _safe_member_name(info.filename)
        key = info.filename.casefold()
        if key in seen_paths:
            raise ValueError(f"Duplicate ZIP member path: {info.filename!r}")
        seen_paths.add(key)
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise ValueError(f"Symbolic link in ZIP archive is forbidden: {info.filename!r}")
        file_type = stat.S_IFMT(mode)
        if file_type and file_type not in {stat.S_IFREG, stat.S_IFDIR}:
            raise ValueError(f"Special ZIP entry is forbidden: {info.filename!r}")
        if info.is_dir():
            continue
        if parsed is None:
            raise ValueError(f"Unrecognized file in DigiFace-1M ZIP: {info.filename!r}")
        source_directory, identity_number, image_number = parsed
        if not 0 <= identity_number <= 1999:
            raise ValueError(f"Identity outside the selected official P1 shard: {info.filename!r}")
        previous_directory = source_directory_by_id.setdefault(identity_number, source_directory)
        if previous_directory != source_directory:
            raise ValueError(
                f"Multiple ZIP directories map to the same identity {identity_number}: "
                f"{previous_directory!r} and {source_directory!r}"
            )
        if image_number in image_indices_by_id[identity_number]:
            raise ValueError(
                f"Duplicate numeric image index {image_number} for identity {identity_number}"
            )
        image_indices_by_id[identity_number].add(image_number)
        if info.file_size <= 0 or info.file_size > MAX_IMAGE_BYTES:
            raise ValueError(f"Invalid or oversized image member: {info.filename!r}")
        if info.compress_size <= 0 or info.file_size / info.compress_size > 10_000:
            raise ValueError(f"Suspicious compression ratio: {info.filename!r}")
        images[identity_number].append(info)
    if not images:
        raise ValueError("No DigiFace-1M subject images found in official archive")
    return images


def prepare_digiface_subset(
    target: str | Path,
    identity_count: int = 200,
    seed: int = 20261122,
    confirm_ruda_noncommercial: bool = False,
    url: str = DIGIFACE_PART_P1_72_URL,
    max_range_bytes: int = DEFAULT_RANGE_BUDGET,
    reserve_bytes: int = DEFAULT_RESERVE_BYTES,
    expected_images_per_identity: int = EXPECTED_IMAGES_PER_IDENTITY,
    block_size: int = 1024 ** 2,
    cache_blocks: int = 8,
    project_root: str | Path = ROOT,
) -> dict:
    if not confirm_ruda_noncommercial:
        raise PermissionError(
            "DigiFace-1M use is gated: review and accept the Microsoft R-UDA for "
            "non-commercial research before making any network request"
        )
    if not 100 <= int(identity_count) <= 300:
        raise ValueError("Pilot identity_count must be between 100 and 300")
    if expected_images_per_identity < 2:
        raise ValueError("At least two images per identity are required")
    root = Path(project_root).resolve()
    destination = _project_path(target, root)
    if destination.exists():
        raise FileExistsError(f"Destination exists and is preserved: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    reader = HttpRangeReader(
        url, max_range_bytes=max_range_bytes,
        block_size=block_size, cache_blocks=cache_blocks,
    )
    stage = destination.parent / f".{destination.name}.staging-{uuid.uuid4().hex}"
    stage.mkdir()
    try:
        with zipfile.ZipFile(reader, "r") as zf:
            files_by_id = _index_archive(zf)
            available = sorted(
                identity for identity, entries in files_by_id.items()
                if 0 <= identity <= 1999 and len(entries) >= 2
            )
            if len(available) < identity_count:
                raise ValueError(
                    f"Need {identity_count} eligible identities in official shard; found {len(available)}"
                )
            rng = random.Random(int(seed))
            selected = sorted(rng.sample(available, int(identity_count)))
            selected_info = {
                identity: sorted(
                    files_by_id[identity],
                    key=lambda item: (_safe_member_name(item.filename)[2], item.filename.casefold()),
                )
                for identity in selected
            }
            selected_uncompressed = sum(
                info.file_size for items in selected_info.values() for info in items
            )
            if selected_uncompressed > 4 * 1024 ** 3:
                raise ValueError("Selected subset exceeds 4 GiB uncompressed safety limit")
            free_bytes = shutil.disk_usage(destination.parent).free
            estimated_working = int(selected_uncompressed * 2.5) + int(reserve_bytes)
            if free_bytes < estimated_working:
                raise OSError(
                    f"Insufficient safe disk space: free={free_bytes}, "
                    f"estimated raw+aligned+reserve={estimated_working} bytes"
                )

            raw_root = stage / "raw"
            raw_root.mkdir()
            raw_rows = []
            identity_map = {}
            image_counts = {}
            duplicate_hashes: dict[str, list[str]] = defaultdict(list)
            unreadable = []
            image_total = sum(len(items) for items in selected_info.values())
            for person_index, source_identity in enumerate(selected, 1):
                identity = f"person_{person_index:05d}"
                first_parsed = _safe_member_name(selected_info[source_identity][0].filename)
                if first_parsed is None or first_parsed[1] != source_identity:
                    raise ValueError("Selected ZIP entries do not preserve their identity folder")
                identity_map[identity] = {
                    "source_identity_directory": first_parsed[0],
                    "source_identity_number": source_identity,
                }
                copied = 0
                for image_index, info in enumerate(selected_info[source_identity], 1):
                    parsed = _safe_member_name(info.filename)
                    if parsed is None or parsed[1] != source_identity:
                        raise AssertionError("ZIP identity index changed during reading")
                    source_rel = PurePosixPath(info.filename).as_posix()
                    relative = f"{identity}/img_{image_index:04d}.png"
                    row = {
                        "identity": identity, "path": relative, "source_rel": source_rel,
                        "source_image_index": parsed[2],
                        "status": "unreadable", "sha256": None,
                        "width": None, "height": None,
                    }
                    try:
                        with zf.open(info, "r") as stream:
                            payload = stream.read(MAX_IMAGE_BYTES + 1)
                        if len(payload) != info.file_size or len(payload) > MAX_IMAGE_BYTES:
                            raise ValueError("invalid_member_length_or_crc")
                        with Image.open(io.BytesIO(payload)) as image:
                            image.verify()
                        with Image.open(io.BytesIO(payload)) as image:
                            image.load()
                            width, height = image.size
                        if width <= 0 or height <= 0:
                            raise ValueError("invalid_image_dimensions")
                    except (zipfile.BadZipFile, UnidentifiedImageError, OSError, ValueError) as exc:
                        row["reason"] = f"invalid_image_or_crc:{type(exc).__name__}"
                        unreadable.append({"source_rel": source_rel, "reason": row["reason"]})
                        raw_rows.append(row)
                        continue
                    file_path = raw_root / relative
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    with file_path.open("xb") as out:
                        out.write(payload)
                    digest = hashlib.sha256(payload).hexdigest()
                    row.update({
                        "path": relative, "status": "readable", "sha256": digest,
                        "width": int(width), "height": int(height),
                    })
                    raw_rows.append(row)
                    duplicate_hashes[digest].append(relative)
                    copied += 1
                image_counts[identity] = copied

            write_jsonl(stage / "raw_manifest.jsonl", raw_rows)
            write_json_atomic(stage / "identity_map.json", identity_map)
            exact_duplicate_groups = [
                paths for paths in duplicate_hashes.values() if len(paths) > 1
            ]
            retained_ids = sum(count >= 2 for count in image_counts.values())
            warnings = []
            if any(len(selected_info[source_identity]) != expected_images_per_identity
                   for source_identity in selected):
                warnings.append(
                    f"one_or_more_selected_identities_differ_from_expected_{expected_images_per_identity}_images"
                )
            if unreadable:
                warnings.append("one_or_more_archive_images_failed_crc_or_image_decode")
            if retained_ids < 100:
                warnings.append("fewer_than_100_identities_have_two_readable_images")
            report = {
                "state": "PREPARED_WITH_WARNINGS" if warnings else "PREPARED",
                "dataset": "Microsoft DigiFace-1M; synthetic; exploratory experiment",
                "license": {
                    "name": "Research Use of Data Agreement v1.0",
                    "url": R_UDA_URL,
                    "confirmation_flag_was_set": True,
                    "scope": "computational use for non-commercial research only",
                    "commercial_product_service_use": "prohibited",
                    "consideration_for_use_or_redistribution": "prohibited",
                    "redistribution_requires_attribution_and_same_agreement": True,
                },
                "source": {
                    "url": url, "etag": reader.etag, "last_modified": reader.last_modified,
                    "archive_content_length_bytes": reader.size,
                    "whole_archive_saved_locally": False,
                    "range_requests": reader.range_requests,
                    "range_bytes_received": reader.bytes_received,
                    "selected_uncompressed_bytes": selected_uncompressed,
                },
                "seed": int(seed),
                "requested_identity_count": int(identity_count),
                "source_identity_count_in_archive": len(available),
                "selected_source_identity_numbers": selected,
                "selected_image_entries": image_total,
                "readable_images_copied": sum(image_counts.values()),
                "unreadable_images_marked": len(unreadable),
                "unreadable": unreadable,
                "images_per_identity": image_counts,
                "identity_count_with_at_least_two_readable_images": retained_ids,
                "exact_duplicate_groups": exact_duplicate_groups,
                "session_metadata_available": False,
                "warnings": warnings,
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "limitations": [
                    "Synthetic-to-synthetic exploratory research only; not proof of employee or production performance.",
                    "No capture-session metadata is provided; session independence is not claimed.",
                    "Synthetic rendering may not match real webcam images or their distributions.",
                ],
            }
            write_json_atomic(stage / "preparation_report.json", report)
        if destination.exists():
            raise FileExistsError(f"Destination appeared during preparation; preserved: {destination}")
        stage.rename(destination)
        return {**report, "prepared_root": str(destination)}
    except Exception:
        stage_abs = stage.resolve()
        parent_abs = destination.parent.resolve()
        if stage_abs.parent == parent_abs and stage_abs.name.startswith(f".{destination.name}.staging-"):
            shutil.rmtree(stage_abs)
        raise
    finally:
        reader.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare a 100-300 identity DigiFace-1M pilot via bounded official HTTP ranges"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "dataset/digiface/selected")
    parser.add_argument("--identities", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20261122)
    parser.add_argument("--max-range-gib", type=float, default=1.0)
    parser.add_argument("--reserve-gib", type=float, default=4.0)
    parser.add_argument(
        "--accept-ruda-noncommercial", action="store_true",
        help="Only after the team has reviewed and agreed to the official R-UDA terms",
    )
    args = parser.parse_args()
    try:
        if args.max_range_gib <= 0 or args.reserve_gib < 0:
            parser.error("Range budget must be positive and disk reserve non-negative")
        result = prepare_digiface_subset(
            target=args.output, identity_count=args.identities, seed=args.seed,
            confirm_ruda_noncommercial=args.accept_ruda_noncommercial,
            max_range_bytes=int(args.max_range_gib * 1024 ** 3),
            reserve_bytes=int(args.reserve_gib * 1024 ** 3),
        )
    except Exception as exc:
        parser.exit(2, f"DigiFace preparation stopped safely: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
