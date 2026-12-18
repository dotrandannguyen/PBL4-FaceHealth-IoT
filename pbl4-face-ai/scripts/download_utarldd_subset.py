"""Download individual UTA-RLDD clips and verify them against the official ZIP index."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path, PurePosixPath
import re
from time import sleep
from urllib.parse import quote
from urllib.request import Request, urlopen
import zipfile
import zlib


ARCHIVES = (
    "16x8afSOwfbdGAjUbfRFvwGj1ie8Lf5Do", "1qPoJ06jeznytP_BGJ25hxdQy7eYTTjyk",
    "12uVMVLv_kRXzQb4QDdru9RK3G9hzfpPQ", "1nYGUpqE3x5ZeRLgDeMlUN4K_ccPjM2pe",
    "1-JhE5TfkNyr4UbQk6PSkkpI7z-SChkWS", "1LZU5KfJkFMj2pIkGwb3RjHDazoUfxSYQ",
    "1IYKdrjvawf90bG_cfeoWA4rZSymllFbD", "1zJlASBwABBgVSULQLiia0R_Eqar8_B3D",
    "16w30wEgcAbaUr4gx9o4sl_2TbIunD5yA", "1loOQE1-hoNM5dIOjXHI2Ss5NjjoPZcX6",
)
MiB = 1024 ** 2
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / ".pbl4-run" / "ai2-temporal" / "videos"
MIRROR = "https://www.kaggle.com/api/v1/datasets/download/thuannn18022005/uta-rldd-full/"


class RangeReader(io.RawIOBase):
    def __init__(self, file_id):
        super().__init__()
        self.url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
        self.size = None
        self.position = 0
        with self.request(0, 1):
            pass

    def request(self, offset, count):
        end = offset + count - 1
        request = Request(
            f"{self.url}&pbl4_range={offset}-{end}",
            headers={"Range": f"bytes={offset}-{end}", "Accept-Encoding": "identity"},
        )
        response = urlopen(request, timeout=35)
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
        if response.status != 206 or not match or tuple(map(int, match.groups()[:2])) != (offset, end):
            response.close()
            raise ValueError("Drive did not honor the requested range. No full ZIP was downloaded.")
        size = int(match.group(3))
        if self.size is not None and self.size != size:
            response.close()
            raise ValueError("ZIP size changed between range requests")
        self.size = size
        return response

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        if base + offset < 0:
            raise OSError("Invalid ZIP offset")
        self.position = base + offset
        return self.position

    def read(self, count=-1):
        remaining = max(0, self.size - self.position)
        count = remaining if count < 0 else min(count, remaining)
        if count > 4 * MiB:
            raise ValueError("Refusing a large ZIP metadata read")
        if not count:
            return b""
        with self.request(self.position, count) as response:
            data = response.read(count)
        self.position += len(data)
        return data

    def seekable(self):
        return True


def inspect_archive(index):
    file_id = ARCHIVES[index - 1]
    pairs = {}
    with RangeReader(file_id) as reader, zipfile.ZipFile(reader) as archive:
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            if (len(path.parts) != 3 or not path.parent.name.isdecimal()
                    or path.stem not in ("0", "10") or path.suffix.lower() not in (".mp4", ".mov", ".m4v", ".avi")):
                continue
            key = (f"F{(index + 1) // 2}_{int(path.parent.name):02d}", path.stem)
            pairs[key] = (file_id, entry)
    return pairs


def valid_clip(target, entry):
    if not target.is_file() or target.stat().st_size != entry.file_size:
        return False
    crc = 0
    with target.open("rb") as video:
        for block in iter(lambda: video.read(MiB), b""):
            crc = zlib.crc32(block, crc)
    return crc == entry.CRC


def fetch_clip(item):
    entry, target = item
    mirror_path = PurePosixPath(entry.filename).parts[0] + "/" + entry.filename
    request = Request(MIRROR + quote(mirror_path, safe=""), headers={"Accept-Encoding": "identity"})
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(3):
        try:
            with urlopen(request, timeout=45) as response:
                if response.status != 200 or response.headers.get("Content-Length") != str(entry.file_size):
                    raise ValueError("Mirror response does not match the expected individual video size")
                remaining = entry.file_size
                with partial.open("wb") as output:
                    while remaining:
                        block = response.read(min(MiB, remaining))
                        if not block:
                            raise OSError("Incomplete clip response")
                        remaining -= len(block)
                        output.write(block)
            if not valid_clip(partial, entry):
                raise OSError("Clip did not match the official ZIP size/CRC")
            partial.replace(target)
            print(f"Downloaded {target.parent.name}/{target.name} ({entry.file_size / MiB:.1f} MiB)", flush=True)
            return
        except (OSError, ValueError, zlib.error) as exc:
            partial.unlink(missing_ok=True)
            if attempt == 2:
                raise
            print(f"Retrying {target.name}: {exc}", flush=True)
            sleep(2 ** attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--archives", type=int, nargs="+", choices=range(1, 11), default=[1, 2, 3, 4])
    parser.add_argument("--subjects", nargs="*", help="Specific IDs from --list, e.g. F1_06")
    parser.add_argument("--budget-mib", type=int, default=1800)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=4) as executor:
        pairs = {key: value for archive in executor.map(inspect_archive, args.archives)
                 for key, value in archive.items()}
    subjects = sorted(subject for subject, label in pairs if label == "0" and (subject, "10") in pairs)
    if args.list:
        for subject in subjects:
            sizes = [pairs[subject, label][1].file_size / MiB for label in ("0", "10")]
            print(f"{subject}: Alert {sizes[0]:.1f} MiB, Drowsy {sizes[1]:.1f} MiB, total {sum(sizes):.1f} MiB")
        return
    if not args.subjects or not set(args.subjects).issubset(subjects):
        parser.error("Choose valid paired subjects using --list first")
    items = []
    for subject in dict.fromkeys(args.subjects):
        for label in ("0", "10"):
            _, entry = pairs[subject, label]
            target = args.output / subject / (label + PurePosixPath(entry.filename).suffix.lower())
            if not valid_clip(target, entry):
                items.append((entry, target))
    total = sum(entry.file_size for entry, _ in items)
    if not 0 < args.budget_mib or total > args.budget_mib * MiB:
        parser.error(f"Selected clips require {total / MiB:.1f} MiB, exceeding the download budget")
    print(f"Downloading {len(items)} original clips, {total / MiB:.1f} MiB", flush=True)
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(fetch_clip, items))


if __name__ == "__main__":
    main()
