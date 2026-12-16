from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.lfw_split import make_lfw_splits


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create identity-disjoint DigiFace exploratory train/validation/test manifests"
    )
    parser.add_argument("--selected-root", type=Path, default=ROOT / "dataset/digiface/selected")
    parser.add_argument("--processed-root", type=Path, default=ROOT / "dataset/digiface/processed_320")
    parser.add_argument("--processed-manifest", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=ROOT / "dataset/digiface/splits")
    parser.add_argument("--seed", type=int, default=20261122)
    parser.add_argument("--train-identities", type=int, default=60)
    parser.add_argument("--validation-known-identities", type=int, default=15)
    parser.add_argument("--test-known-identities", type=int, default=15)
    parser.add_argument("--unknown-identities-per-split", type=int, default=5)
    parser.add_argument("--train-images-per-identity", type=int, default=0,
                        help="0 keeps all train images; set to 2 only for a small technical run")
    parser.add_argument("--evaluation-images-per-identity", type=int, default=3,
                        help="one gallery plus known probes; unknowns use the same cap")
    args = parser.parse_args()
    processed_manifest = args.processed_manifest or args.processed_root / "manifest.jsonl"
    summary = make_lfw_splits(
        processed_manifest, args.selected_root / "raw_manifest.jsonl",
        args.processed_root, args.output, args.train_identities,
        args.validation_known_identities, args.test_known_identities,
        args.unknown_identities_per_split, args.seed, args.train_images_per_identity,
        evaluation_images_per_identity=args.evaluation_images_per_identity,
        dataset_name="DigiFace-1M synthetic-only exploratory experiment",
        limitations=[
            "Synthetic-to-synthetic exploratory evaluation only; not evidence of real employee or attendance performance.",
            "No capture-session metadata is provided; session independence is not claimed.",
            "Identities are disjoint across backbone training, validation, and test roles.",
        ],
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
