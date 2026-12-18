"""Bounded DROZY research download and independently referenced triplet extraction."""

import argparse
from pathlib import Path
import struct
import time
import urllib.request
import zipfile
import zlib

from .ai2_temporal_training import RUN_DIR
from .ai2_triplet import TripletExtractor
from .ai2_triplet_data import read_three
from .ai2_upgrade import save_json

ROOT = RUN_DIR / "triplet-retrain" / "drozy"
SOURCE = "https://orbi.uliege.be/bitstream/2268/191620/4/DROZY.zip"
MAX_BYTES = 2_800_000_000


def download(root, budget_minutes=120):
    archive = root / "DROZY.zip"
    if archive.is_file():
        return archive
    deadline = time.monotonic() + budget_minutes * 60
    root.mkdir(parents=True, exist_ok=True)
    partial = root / "DROZY.zip.part"
    # The host serves the ZIP as a stream. Keep the connection after checking the
    # first video so a successful pilot is not fetched again.
    with urllib.request.urlopen(SOURCE, timeout=60) as incoming, partial.open("wb") as output:
        def take(count):
            if time.monotonic() >= deadline:
                raise TimeoutError("DROZY download time budget exhausted")
            chunk = incoming.read(count)
            if len(chunk) != count:
                raise OSError("DROZY stream ended during feasibility sample")
            output.write(chunk)
            return chunk

        while output.tell() < 110_000_000:
            header = take(30)
            fields = struct.unpack("<IHHHHHIIIHH", header)
            magic, _, flags, method, _, _, crc, compressed, size, name_len, extra_len = fields
            if magic != 0x04034B50 or flags & 8 or compressed > 105_000_000:
                raise ValueError("Unexpected DROZY ZIP layout")
            name = take(name_len).decode("utf-8")
            take(extra_len)
            payload = take(compressed)
            if not name.endswith(("/KSS.txt", "/1-1.mp4")):
                continue
            content = zlib.decompress(payload, -15) if method == zipfile.ZIP_DEFLATED else payload
            if len(content) != size or zlib.crc32(content) != crc:
                raise ValueError("DROZY feasibility member failed CRC")
            path = root / Path(name).name
            path.write_bytes(content)
            if not name.endswith("/1-1.mp4"):
                continue
            with TripletExtractor() as extractor:
                valid = sum(extractor.extract(read_three(path, time))[0] is not None for time in (45, 90, 135, 180))
            save_json(root / "pilot.json", {"source": SOURCE, "video": path.name, "valid": valid,
                                           "attempted": 4, "bytes_read": output.tell(), "domain": "NIR"})
            if valid < 2:
                raise ValueError(f"DROZY NIR pilot only passed {valid}/4 groups")
            print(f"DROZY NIR pilot {valid}/4; continuing bounded archive download.", flush=True)
            break
        else:
            raise ValueError("No suitable DROZY pilot member found")
        marker = output.tell()
        for chunk in iter(lambda: incoming.read(2 ** 20), b""):
            if time.monotonic() >= deadline:
                raise TimeoutError("DROZY download time budget exhausted")
            if output.tell() + len(chunk) > MAX_BYTES:
                raise ValueError("DROZY download exceeded budget")
            output.write(chunk)
            if output.tell() - marker >= 256 * 1024 ** 2:
                marker = output.tell()
                print(f"DROZY {marker / 2**20:.0f} MiB", flush=True)
    with zipfile.ZipFile(partial) as package:
        if not any("/pvt-rt/" in name for name in package.namelist()):
            raise ValueError("Missing PVT annotations in DROZY")
    partial.replace(archive)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", required=True)
    parser.add_argument("--budget-minutes", type=float, default=120)
    args = parser.parse_args()
    print(f"DROZY archive ready: {download(ROOT, args.budget_minutes)}", flush=True)


if __name__ == "__main__":
    main()
