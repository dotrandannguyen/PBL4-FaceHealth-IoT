from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.model.export import export_finetuned


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the trained 512D backbone to ONNX and verify parity")
    parser.add_argument("--checkpoint", type=Path, default=ROOT / "checkpoints/best.pt")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "models/finetuned/iresnet50_arcface_finetuned.onnx")
    parser.add_argument("--report", type=Path,
                        default=ROOT / "reports/onnx_export_verification.json")
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    args = parser.parse_args()
    result = export_finetuned(args.checkpoint, args.output, args.report, args.device)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
