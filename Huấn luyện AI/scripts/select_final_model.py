from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from src.utils.io import sha256_file, write_json_atomic

ROOT = Path(__file__).resolve().parents[1]


def select(comparison_path: Path, output_path: Path, target_far: float = 0.01) -> dict:
    comparison_path = comparison_path.resolve()
    output_path = output_path.resolve()
    if output_path.exists():
        raise FileExistsError(f"Preserving existing model-selection record: {output_path}")
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    if comparison.get("state") != "EVALUATED" or comparison.get("target_split") != "validation":
        raise ValueError("Final model selection requires one completed Validation comparison")
    if comparison.get("threshold_calibrated_on") != "validation only" or comparison.get("test_used_for_selection") is not False:
        raise ValueError("Validation threshold provenance is invalid or Test was used")
    models = comparison.get("models", {})
    if set(models) != {"buffalo_original", "buffalo_finetuned"}:
        raise ValueError("The final comparison must contain exactly Buffalo original and final fine-tuned")

    def key(model: dict) -> tuple:
        metrics = model.get("target_metrics", {})
        vals = (metrics.get("open_set_identification_accuracy"),
                metrics.get("known_identification_accuracy"),
                metrics.get("unknown_false_accept_rate"),
                metrics.get("known_false_reject_rate"),
                (metrics.get("classification_metrics") or {}).get("macro_f1"))
        if any(value is None or not isinstance(value, (int, float)) for value in vals):
            raise ValueError(f"Validation metrics missing for final selection: {vals}")
        far = float(vals[2])
        # Only candidates that meet the prespecified validation FAR ceiling are eligible.
        eligible = far <= target_far
        latency = model.get("offline_processing_time_per_probe_ms")
        latency_key = -float(latency) if isinstance(latency, (int, float)) else float("-inf")
        return (int(eligible), float(vals[0]), float(vals[1]), -far, -float(vals[3]),
                float(vals[4]), latency_key)

    keys = {name: key(models[name]) for name in ("buffalo_original", "buffalo_finetuned")}
    if not any(value[0] for value in keys.values()):
        raise ValueError(f"Neither model met the Validation FAR target {target_far}")
    # Conservative deterministic tie: Buffalo original remains selected if keys tie.
    selected = max(("buffalo_original", "buffalo_finetuned"), key=lambda name: keys[name])
    result = {
        "state": "MODEL_SELECTION_FROZEN",
        "created_unix_time": int(time.time()),
        "selected_model": selected,
        "selection_rule": "Among models with validation FAR <= prespecified target, maximize open-set identification accuracy, then known accuracy, lower FAR, lower FRR, Macro-F1, then lower measured processing latency; exact ties retain Buffalo original.",
        "target_far": float(target_far),
        "test_used_for_selection": False,
        "validation_comparison_path": str(comparison_path),
        "validation_comparison_sha256": sha256_file(comparison_path),
        "candidate_keys": keys,
        "test_status": "NOT_ESTABLISHED: DigiFace source pool and historical test were used during prior model development; fresh unseen test data is required.",
    }
    write_json_atomic(output_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze final Buffalo choice using Validation only")
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target-far", type=float, default=0.01)
    args = parser.parse_args()
    print(json.dumps(select(args.comparison, args.output, args.target_far), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
