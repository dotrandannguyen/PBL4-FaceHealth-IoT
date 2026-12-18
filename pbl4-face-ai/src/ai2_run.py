"""Resume local AI2 data download, extraction, training and evaluation."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from .ai2_temporal import FEATURE_NAMES, WindowSettings
from .ai2_temporal_training import RUN_DIR, discover_videos, extract_dataset, load_model, train_model


SUBJECTS = (
    "F1_04", "F1_10", "F2_16", "F2_17", "F2_18", "F2_20", "F2_21", "F2_24",
    "F3_27", "F3_31", "F3_34", "F3_35", "F4_44", "F4_45", "F5_51",
)
TEST_SUBJECTS = ["F1_04", "F1_10", "F3_31", "F4_44", "F5_51"]


def missing_subjects(videos):
    present = discover_videos(videos, require=False)
    return [subject for subject in SUBJECTS if any(
        (subject, label) not in present or present[subject, label].stat().st_size == 0
        for label in ("Normal", "Fatigue")
    )]


def current_report(dataset, model_path, metrics_path):
    if not model_path.is_file() or not metrics_path.is_file():
        return None
    report = json.loads(metrics_path.read_text(encoding="utf-8"))
    if (report.get("dataset_sha256") != hashlib.sha256(dataset.read_bytes()).hexdigest()
            or report.get("test_subjects") != TEST_SUBJECTS
            or report.get("training_only_group_cv") is not None
            or report.get("selected_features") != [name for name in FEATURE_NAMES if name != "pitch_median_deg"]):
        return None
    load_model(model_path)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    videos = RUN_DIR / "videos"
    dataset, model_path, metrics_path = (RUN_DIR / name for name in ("features.csv", "model.joblib", "metrics.json"))
    try:
        missing = missing_subjects(videos)
        if missing:
            downloader = Path(__file__).resolve().parents[1] / "scripts" / "download_utarldd_subset.py"
            subprocess.run(
                [sys.executable, "-B", str(downloader), "--output", str(videos), "--archives",
                 *(str(index) for index in range(1, 10)), "--budget-mib", "7400", "--subjects", *missing],
                check=True,
            )
        else:
            print("Reusing the 30 local video files.", flush=True)
        if missing_subjects(videos):
            raise ValueError("The selected set is incomplete after downloading")
        extract_dataset(videos, dataset, RUN_DIR / "progress.sqlite3", WindowSettings(),
                        start_seconds=60, max_seconds=180, workers=args.workers, subject_ids=SUBJECTS)
        report = current_report(dataset, model_path, metrics_path)
        if report is None:
            train_model(dataset, model_path, metrics_path, TEST_SUBJECTS)
            report = current_report(dataset, model_path, metrics_path)
            if report is None:
                raise ValueError("Saved model and evaluation do not match the extracted dataset")
        else:
            print("Reusing the model and metrics for this dataset.", flush=True)
        print(f"Accuracy {report['accuracy']:.2%} | Balanced accuracy {report['balanced_accuracy']:.2%} "
              f"| Test: {report['test_rows']} windows from {len(TEST_SUBJECTS)} people", flush=True)
    except KeyboardInterrupt:
        parser.exit(130, "Stopped. Run the same command to resume saved video chunks.\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
