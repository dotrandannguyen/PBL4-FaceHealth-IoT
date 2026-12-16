from __future__ import annotations
import hashlib, json, shutil, tarfile, urllib.request, uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from PIL import Image
from src.utils.io import write_json_atomic, write_jsonl

ROOT = Path(__file__).resolve().parents[2]
URL = "https://ndownloader.figshare.com/files/5976015"
SHA256 = "b47c8422c8cded889dc5a13418c4bc2abbda121092b3533a83306f90d900100a"
TOP = "lfw_funneled"
SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_DOWNLOAD = 1024**3
MAX_EXPANDED = 2 * 1024**3
MAX_MEMBERS = 100_000

def project_path(value):
    path = Path(value)
    path = (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
    root = ROOT.resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"Path must stay inside training project: {path}")
    return path

def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def verify_archive(path, expected_sha256=SHA256):
    path = project_path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    actual = sha256_file(path)
    if actual.lower() != expected_sha256.lower():
        raise ValueError(f"SHA-256 mismatch: expected {expected_sha256}, got {actual}; file preserved")
    return {"path": str(path), "sha256": actual, "bytes": path.stat().st_size, "verified": True}

def download_archive(path, expected_sha256=SHA256, url=URL, timeout=60):
    target = project_path(path)
    if target.exists():
        if target.is_file():
            return {**verify_archive(target, expected_sha256), "downloaded": False, "reused_existing": True}
        raise FileExistsError(f"Archive target exists; preserved: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.partial")
    h, size = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PBL4-ArcFace-Training/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as response, temp.open("xb") as out:
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > MAX_DOWNLOAD:
                raise ValueError("Download exceeds 1 GiB safety limit")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise ValueError("Download exceeds 1 GiB safety limit")
                h.update(chunk)
                out.write(chunk)
        actual = h.hexdigest()
        if actual.lower() != expected_sha256.lower():
            raise ValueError(f"Downloaded LFW SHA-256 mismatch: {actual}")
        if target.exists():
            raise FileExistsError(f"Target appeared during download; preserved: {target}")
        temp.rename(target)
        return {"path": str(target), "sha256": actual, "bytes": size,
                "verified": True, "downloaded": True, "reused_existing": False}
    finally:
        if temp.exists():
            temp.unlink()

def _member_target(stage, name):
    if not name or "\\" in name or "\x00" in name:
        raise ValueError(f"Unsafe archive path: {name!r}")
    p, win = PurePosixPath(name), PureWindowsPath(name)
    parts = tuple(part for part in p.parts if part not in ("", "."))
    if p.is_absolute() or win.is_absolute() or win.drive or not parts:
        raise ValueError(f"Absolute/empty archive path: {name!r}")
    if any(part == ".." or ":" in part or part.endswith((" ", ".")) for part in parts):
        raise ValueError(f"Unsafe archive path: {name!r}")
    root = stage.resolve()
    target = stage.joinpath(*parts).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Archive path escapes extraction root: {name!r}")
    return target

def _safe_extract(archive, stage):
    seen, total, count = {}, 0, 0
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if len(members) > MAX_MEMBERS:
            raise ValueError("Too many archive entries")
        checked = []
        for member in members:
            dest = _member_target(stage, member.name)
            key = PurePosixPath(member.name).as_posix().rstrip("/")
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise ValueError(f"Links and special files are forbidden: {member.name!r}")
            if key in seen and not (member.isdir() and seen[key]):
                raise ValueError(f"Duplicate archive path: {member.name!r}")
            seen[key] = member.isdir()
            if member.isfile():
                total += member.size
                count += 1
                if member.size < 0 or total > MAX_EXPANDED:
                    raise ValueError("Invalid size or archive exceeds 2 GiB expanded limit")
            checked.append((member, dest))
        for member, dest in checked:
            if member.isdir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            stream = tar.extractfile(member)
            if stream is None:
                raise ValueError(f"Cannot read archive member: {member.name}")
            written = 0
            with stream, dest.open("xb") as out:
                while chunk := stream.read(1024 * 1024):
                    written += len(chunk)
                    if written > member.size:
                        raise ValueError(f"Member exceeds declared size: {member.name}")
                    out.write(chunk)
            if written != member.size:
                raise ValueError(f"Truncated archive member: {member.name}")
    return {"file_count": count, "uncompressed_bytes": total}

def extract_verified_archive(archive_path, destination, expected_sha256=SHA256):
    archive = project_path(archive_path)
    info = verify_archive(archive, expected_sha256)
    target = project_path(destination)
    if target.exists():
        receipt = target / "lfw_source_receipt.json"
        if receipt.is_file():
            saved = json.loads(receipt.read_text(encoding="utf-8"))
            if saved.get("archive_sha256") == info["sha256"] and (target / TOP).is_dir():
                return {"state": "REUSED_VERIFIED_EXTRACTION", "destination": str(target),
                        "source_root": str(target / TOP), "archive_sha256": info["sha256"]}
        raise FileExistsError(f"Extraction destination exists; preserved: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.parent / f".{target.name}.staging-{uuid.uuid4().hex}"
    stage.mkdir()
    try:
        details = _safe_extract(archive, stage)
        source = stage / TOP
        n_images = sum(p.is_file() and p.suffix.lower() in SUFFIXES for p in source.rglob("*")) if source.is_dir() else 0
        if not n_images:
            raise ValueError(f"No images found under expected {TOP}/ folder")
        receipt = {"state": "EXTRACTED_VERIFIED_ARCHIVE", "archive_sha256": info["sha256"],
                   "archive_bytes": info["bytes"], "image_files": int(n_images),
                   "tar_extraction": details, "extracted_at_utc": datetime.now(timezone.utc).isoformat()}
        write_json_atomic(stage / "lfw_source_receipt.json", receipt)
        if target.exists():
            raise FileExistsError(f"Destination appeared during extraction: {target}")
        stage.rename(target)
        return {"state": receipt["state"], "destination": str(target),
                "source_root": str(target / TOP), "archive_sha256": info["sha256"],
                "image_file_count": int(n_images), "tar_extraction": details}
    except Exception:
        stage_abs, parent_abs = stage.resolve(), target.parent.resolve()
        if stage_abs.parent == parent_abs and stage_abs.name.startswith(f".{target.name}.staging-"):
            shutil.rmtree(stage_abs)
        raise

def _readable_image(path):
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
            w, h = im.size
        return w > 0 and h > 0, int(w), int(h)
    except Exception:
        return False, None, None

def prepare_pseudonymous_lfw(source_root, prepared_root, archive_sha256=SHA256):
    source, target = project_path(source_root), project_path(prepared_root)
    if not source.is_dir():
        raise FileNotFoundError(source)
    if target.exists():
        receipt_path = target / "lfw_preparation_receipt.json"
        if receipt_path.is_file():
            saved = json.loads(receipt_path.read_text(encoding="utf-8"))
            if saved.get("archive_sha256") == archive_sha256 and (target / "raw").is_dir():
                return {**saved, "state": "REUSED_PSEUDONYMOUS_COPY", "prepared_root": str(target)}
        raise FileExistsError(f"Prepared destination exists; preserved: {target}")
    people = sorted((p for p in source.iterdir() if p.is_dir() and not p.is_symlink()),
                    key=lambda p: p.name.casefold())
    if not people:
        raise ValueError(f"No identity folders found: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.parent / f".{target.name}.staging-{uuid.uuid4().hex}"
    raw = stage / "raw"
    raw.mkdir(parents=True)
    manifest, mapping, counts = [], {}, {}
    by_hash, unreadable, total, readable = defaultdict(list), [], 0, 0
    try:
        for person_index, person in enumerate(people, 1):
            identity = f"person_{person_index:05d}"
            images = sorted((p for p in person.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES),
                            key=lambda p: p.name.casefold())
            mapping[identity] = {"source_identity_directory": person.name, "image_files_found": len(images)}
            copied = 0
            for image_index, image in enumerate(images, 1):
                total += 1
                source_rel = image.relative_to(source).as_posix()
                ok, width, height = _readable_image(image)
                row = {"identity": identity, "source_rel": source_rel, "path": None,
                       "status": "readable" if ok else "unreadable",
                       "sha256": None, "width": width, "height": height}
                if not ok:
                    unreadable.append(source_rel)
                    manifest.append(row)
                    continue
                relative = f"{identity}/img_{image_index:04d}{image.suffix.lower()}"
                dest = raw / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with image.open("rb") as inp, dest.open("xb") as out:
                    while chunk := inp.read(1024 * 1024):
                        digest.update(chunk)
                        out.write(chunk)
                row.update({"path": relative, "sha256": digest.hexdigest()})
                manifest.append(row)
                by_hash[row["sha256"]].append(relative)
                copied += 1
                readable += 1
            counts[identity] = copied
        report = {"state": "PREPARED", "archive_sha256": archive_sha256,
                  "source_root": str(source), "prepared_root": str(target),
                  "identity_count_in_source": len(people),
                  "identity_count_with_readable_images": sum(v > 0 for v in counts.values()),
                  "image_count_found": total, "readable_image_count_copied": readable,
                  "unreadable_image_count_marked": len(unreadable), "image_count_per_identity": counts,
                  "unreadable_source_rel_paths": unreadable,
                  "exact_duplicate_groups_kept_and_reported": [v for v in by_hash.values() if len(v) > 1],
                  "real_names_replaced_by_pseudonymous_paths": True,
                  "source_images_modified_or_deleted": False,
                  "prepared_at_utc": datetime.now(timezone.utc).isoformat()}
        write_jsonl(stage / "raw_manifest.jsonl", manifest)
        write_json_atomic(stage / "identity_map.json", mapping)
        write_json_atomic(stage / "lfw_prepare_report.json", report)
        write_json_atomic(stage / "lfw_preparation_receipt.json",
                          {"state": "PSEUDONYMOUS_COPY_READY", "archive_sha256": archive_sha256,
                           "raw_image_count": readable, "identity_count": len(mapping)})
        if target.exists():
            raise FileExistsError(f"Prepared destination appeared during copy: {target}")
        stage.rename(target)
        return {**report, "prepared_root": str(target)}
    except Exception:
        stage_abs, parent_abs = stage.resolve(), target.parent.resolve()
        if stage_abs.parent == parent_abs and stage_abs.name.startswith(f".{target.name}.staging-"):
            shutil.rmtree(stage_abs)
        raise
