from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.utils.environment import environment_report

def main():
    parser = argparse.ArgumentParser(description="Report Python packages and local hardware")
    parser.add_argument("--output", type=Path, default=None,
                        help="Optional new JSON report path inside this project; existing files are never overwritten")
    args = parser.parse_args()
    result = environment_report(ROOT)
    result["state"] = "GPU_READY" if result.get("cuda", {}).get("available") else "CUDA_UNAVAILABLE"
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.output:
        target = args.output if args.output.is_absolute() else ROOT / args.output
        target = target.resolve()
        if ROOT.resolve() not in target.parents:
            parser.error("Output path must remain inside this training project")
        if target.exists():
            parser.error(f"Refusing to overwrite existing report: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
