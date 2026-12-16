from __future__ import annotations

from pathlib import Path


def plot_comparison(result: dict, output_dir: str | Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    split = result["target_split"]
    models = list(result["models"].items())
    names = [name.replace("buffalo_", "") for name, _ in models]
    metrics = [
        ("known_identification_accuracy", "Known identity accuracy"),
        ("unknown_false_accept_rate", "Unknown false accept rate"),
        ("known_false_reject_rate", "Known false reject rate"),
        ("known_identity_misidentification_rate", "Known identity misidentification"),
        ("no_decision_rate", "No decision rate"),
    ]
    written = []
    values = []
    labels = []
    for field, label in metrics:
        pair = [item["target_metrics"].get(field) for _, item in models]
        if any(value is not None for value in pair):
            labels.append(label)
            values.append([np.nan if value is None else value for value in pair])
    if values:
        matrix = np.asarray(values, dtype=float)
        x = np.arange(len(labels))
        width = 0.36
        fig, axis = plt.subplots(figsize=(11, 5.5))
        for index, name in enumerate(names):
            axis.bar(x + (index - (len(names) - 1) / 2) * width,
                     matrix[:, index], width, label=name)
        axis.set_xticks(x, labels, rotation=15, ha="right")
        axis.set_ylim(0, 1)
        axis.set_ylabel("Rate")
        axis.set_title(f"Buffalo recognition comparison — {split}")
        axis.grid(axis="y", alpha=0.2)
        axis.legend()
        fig.tight_layout()
        path = output_dir / f"{split}_recognition_metrics.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(str(path))

    timing = [item["embedding_timing"].get("embedding_time_per_image_ms_mean") for _, item in models]
    matching = [item.get("matching_time_per_probe_ms") for _, item in models]
    if any(value is not None for value in timing + matching):
        x = np.arange(len(names))
        fig, axis = plt.subplots(figsize=(7, 4.5))
        width = 0.36
        axis.bar(x - width / 2, [np.nan if value is None else value for value in timing],
                 width, label="Embedding inference")
        axis.bar(x + width / 2, [np.nan if value is None else value for value in matching],
                 width, label="MAX cosine matching")
        axis.set_xticks(x, names)
        axis.set_ylabel("Milliseconds per image/probe")
        axis.set_title(f"Offline processing time — {split}")
        axis.grid(axis="y", alpha=0.2)
        axis.legend()
        fig.tight_layout()
        path = output_dir / f"{split}_timing.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(str(path))

    for name, item in models:
        metric = item["target_metrics"]
        genuine = metric["genuine_scores"]
        impostor = metric["impostor_scores"]
        if genuine or impostor:
            fig, axis = plt.subplots(figsize=(7, 4.5))
            if genuine:
                axis.hist(genuine, bins=30, alpha=0.65, label="Genuine")
            if impostor:
                axis.hist(impostor, bins=30, alpha=0.65, label="Impostor")
            axis.axvline(item["validation_threshold"]["threshold"], color="black",
                         linestyle="--", label="Validation threshold")
            axis.set_xlabel("Cosine similarity")
            axis.set_ylabel("Pair count")
            axis.set_title(f"{name} score distribution — {split}")
            axis.legend()
            fig.tight_layout()
            path = output_dir / f"{split}_{name}_scores.png"
            fig.savefig(path, dpi=160)
            plt.close(fig)
            written.append(str(path))

        predictions = metric["predictions"]
        classes = sorted({row["truth"] for row in predictions} |
                         {row["prediction"] for row in predictions})
        if predictions and classes:
            lookup = {label: index for index, label in enumerate(classes)}
            confusion = np.zeros((len(classes), len(classes)), dtype=int)
            for row in predictions:
                confusion[lookup[row["truth"]], lookup[row["prediction"]]] += 1
            fig, axis = plt.subplots(figsize=(max(6, len(classes) * 0.45),
                                             max(5, len(classes) * 0.4)))
            image = axis.imshow(confusion, cmap="Blues")
            axis.set_xticks(range(len(classes)), classes, rotation=90)
            axis.set_yticks(range(len(classes)), classes)
            axis.set_xlabel("Predicted")
            axis.set_ylabel("Actual")
            axis.set_title(f"{name} confusion counts — {split}")
            fig.colorbar(image, ax=axis)
            fig.tight_layout()
            path = output_dir / f"{split}_{name}_confusion.png"
            fig.savefig(path, dpi=160)
            plt.close(fig)
            written.append(str(path))
    return written
