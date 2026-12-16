from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data.lfw import SHA256, download_archive, extract_verified_archive, prepare_pseudonymous_lfw

def main():
    parser = argparse.ArgumentParser(
        description="Prepare LFW locally after the team has reviewed its use rights")
    parser.add_argument("--archive", type=Path, default=ROOT/"dataset/lfw/download/lfw-funneled.tgz")
    parser.add_argument("--source", type=Path, default=ROOT/"dataset/lfw/source")
    parser.add_argument("--prepared", type=Path, default=ROOT/"dataset/lfw/prepared")
    parser.add_argument("--confirm-academic-research-use", action="store_true",
        help="Acknowledge that the team reviewed and authorized academic research use")
    args = parser.parse_args()
    if not args.confirm_academic_research_use:
        parser.error("Review LFW rights first; only then pass --confirm-academic-research-use")
    archive = download_archive(args.archive, SHA256)
    extracted = extract_verified_archive(args.archive, args.source, SHA256)
    prepared = prepare_pseudonymous_lfw(extracted["source_root"], args.prepared, SHA256)
    print(json.dumps({"archive": archive, "extraction": extracted, "prepared": prepared},
                     indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
