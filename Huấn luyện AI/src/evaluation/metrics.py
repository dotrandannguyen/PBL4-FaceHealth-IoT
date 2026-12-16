from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np


UNKNOWN = "UNKNOWN"
NO_DECISION = "NO_DECISION"


def max_cosine_scores(embedding: np.ndarray, gallery: dict[str, list[np.ndarray]]) -> dict[str, float]:
    probe = np.asarray(embedding, dtype=np.float32).reshape(-1)
    if probe.size != 512 or not np.isfinite(probe).all():
        raise ValueError("Probe embedding must be finite and 512D")
    norm = float(np.linalg.norm(probe))
    if norm <= 1e-12:
        raise ValueError("Probe embedding has zero norm")
    probe = probe / norm
    result = {}
    for identity, samples in gallery.items():
        scores = []
        for sample in samples:
            vector = np.asarray(sample, dtype=np.float32).reshape(-1)
            if vector.size != 512 or not np.isfinite(vector).all():
                raise ValueError(f"Invalid gallery embedding for identity {identity}")
            vector_norm = float(np.linalg.norm(vector))
            if vector_norm <= 1e-12:
                raise ValueError(f"Zero-norm gallery embedding for identity {identity}")
            scores.append(float(np.dot(probe, vector / vector_norm)))
        if scores:
            result[str(identity)] = max(scores)
    return result


def calibrate_threshold(genuine_scores: list[float], impostor_scores: list[float],
                        target_far: float = 0.01,
                        far_denominator: int | None = None) -> dict:
    if not 0.0 <= target_far < 1.0:
        raise ValueError("target_far must be in [0,1)")
    if not genuine_scores or not impostor_scores:
        raise ValueError("Threshold calibration requires genuine and unknown-probe MAX-Cosine scores from validation")
    denominator = len(impostor_scores) if far_denominator is None else int(far_denominator)
    if denominator < len(impostor_scores) or denominator <= 0:
        raise ValueError("FAR denominator must cover all valid unknown-probe scores")
    if not all(math.isfinite(value) for value in genuine_scores + impostor_scores):
        raise ValueError("Validation scores contain non-finite values")
    candidates = sorted(set(genuine_scores + impostor_scores + [1.000001]))
    best = None
    for threshold in candidates:
        far = sum(value >= threshold for value in impostor_scores) / denominator
        tar = sum(value >= threshold for value in genuine_scores) / len(genuine_scores)
        if far <= target_far and (best is None or (tar, threshold) > (best["tar"], best["threshold"])):
            best = {"threshold": float(threshold), "far": float(far), "tar": float(tar)}
    if best is None:
        return {"threshold": 1.000001, "far": 0.0, "tar": 0.0,
                "warning": "No validation threshold met the target FAR; all probes will be rejected."}
    best["target_far"] = float(target_far)
    best["genuine_count"] = len(genuine_scores)
    best["impostor_count"] = len(impostor_scores)
    best["far_denominator"] = denominator
    return best

def _macro_metrics(truth: list[str], predicted: list[str]) -> dict:
    labels = sorted(set(truth))
    per_class = {}
    for label in labels:
        tp = sum(actual == label and guess == label for actual, guess in zip(truth, predicted))
        fp = sum(actual != label and guess == label for actual, guess in zip(truth, predicted))
        fn = sum(actual == label and guess != label for actual, guess in zip(truth, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {"precision": precision, "recall": recall, "f1": f1,
                            "support": sum(actual == label for actual in truth)}
    return {
        "macro_precision": float(np.mean([row["precision"] for row in per_class.values()])) if labels else None,
        "macro_recall": float(np.mean([row["recall"] for row in per_class.values()])) if labels else None,
        "macro_f1": float(np.mean([row["f1"] for row in per_class.values()])) if labels else None,
        "per_class": per_class,
    }


def evaluate_open_set(rows: list[dict], embeddings: dict[str, np.ndarray],
                      threshold: float) -> dict:
    gallery: dict[str, list[np.ndarray]] = defaultdict(list)
    probes = []
    gallery_row_count = 0
    gallery_missing_count = 0
    for row in rows:
        path = str(row["path"])
        if row["role"] == "gallery":
            gallery_row_count += 1
            if path in embeddings:
                gallery[str(row["identity"])].append(embeddings[path])
            else:
                gallery_missing_count += 1
        elif row["role"] in {"probe", "unknown_probe"}:
            probes.append(row)
    if not gallery:
        raise ValueError("Evaluation split has no valid gallery embeddings")
    predictions = []
    y_true = []
    y_pred = []
    genuine_scores = []
    impostor_scores = []
    unknown_max_scores = []
    known_total = known_correct = known_rejected = known_misidentified = 0
    unknown_total = unknown_accepted = unknown_rejected = unknown_no_decision = 0
    no_decision = 0
    matched_details = []
    for row in probes:
        path = str(row["path"])
        is_unknown = row["role"] == "unknown_probe"
        truth = UNKNOWN if is_unknown else str(row["identity"])
        y_true.append(truth)
        if path not in embeddings or (not is_unknown and truth not in gallery):
            prediction = NO_DECISION
            no_decision += 1
            if is_unknown:
                unknown_total += 1
                unknown_no_decision += 1
            else:
                # Keep extraction/coverage failures separate from explicit UNKNOWN
                # decisions; otherwise the same failed probe is counted as both
                # a no-decision and a false rejection.
                known_total += 1
            y_pred.append(prediction)
            matched_details.append({"path": path, "truth": truth, "prediction": prediction,
                                    "best_identity": None, "best_similarity": None})
            continue
        scores = max_cosine_scores(embeddings[path], gallery)
        best_identity, best_score = max(scores.items(), key=lambda item: item[1])
        prediction = best_identity if best_score >= threshold else UNKNOWN
        predictions.append({"truth": truth, "prediction": prediction,
                            "best_identity": best_identity, "best_similarity": best_score,
                            "path": path})
        if is_unknown:
            unknown_total += 1
            if prediction != UNKNOWN:
                unknown_accepted += 1
            else:
                unknown_rejected += 1
            impostor_scores.append(best_score)
            unknown_max_scores.append(best_score)
        else:
            known_total += 1
            true_score = scores.get(truth, -1.0)
            other_scores = [value for key, value in scores.items() if key != truth]
            genuine_scores.append(true_score)
            if other_scores:
                impostor_scores.append(max(other_scores))
            if prediction == truth:
                known_correct += 1
            elif prediction == UNKNOWN:
                known_rejected += 1
            else:
                known_misidentified += 1
        y_pred.append(prediction)
        matched_details.append({"path": path, "truth": truth, "prediction": prediction,
                                "best_identity": best_identity,
                                "best_similarity": float(best_score)})
    total = len(probes)
    return {
        "threshold": float(threshold),
        "probe_count": total,
        "gallery_sample_count": gallery_row_count,
        "gallery_embedding_missing_count": gallery_missing_count,
        "gallery_embedding_missing_rate": gallery_missing_count / gallery_row_count if gallery_row_count else None,
        "known_probe_count": known_total,
        "unknown_probe_count": unknown_total,
        "embedding_available_count": total - no_decision,
        "no_decision_count": no_decision,
        "no_decision_rate": no_decision / total if total else None,
        "known_identification_accuracy": known_correct / known_total if known_total else None,
        "unknown_false_accept_rate": unknown_accepted / unknown_total if unknown_total else None,
        "known_false_reject_rate": known_rejected / known_total if known_total else None,
        "known_identity_misidentification_rate": known_misidentified / known_total if known_total else None,
        "known_correct_count": known_correct,
        "known_false_reject_count": known_rejected,
        "known_misidentified_count": known_misidentified,
        "unknown_false_accept_count": unknown_accepted,
        "unknown_correct_rejection_count": unknown_rejected,
        "open_set_identification_accuracy": ((known_correct + unknown_rejected) / total
                                              if total else None),
        "genuine_scores": genuine_scores,
        "impostor_scores": impostor_scores,
        "unknown_max_scores": unknown_max_scores,
        "unknown_no_decision_count": unknown_no_decision,
        "classification_metrics": _macro_metrics(y_true, y_pred),
        "confusion_counts": {
            f"{truth} -> {predicted}": count
            for (truth, predicted), count in Counter(zip(y_true, y_pred)).items()
        },
        "predictions": matched_details,
    }


def calibrate_from_open_set(rows: list[dict], embeddings: dict[str, np.ndarray],
                            target_far: float) -> dict:
    provisional = evaluate_open_set(rows, embeddings, threshold=1.000001)
    calibrated = calibrate_threshold(
        provisional["genuine_scores"], provisional["unknown_max_scores"], target_far,
        far_denominator=provisional["unknown_probe_count"])
    calibrated["calibration_population"] = "validation unknown probes; each score is MAX Cosine over the model-specific gallery"
    calibrated["unknown_probe_scores_available"] = len(provisional["unknown_max_scores"])
    calibrated["unknown_probe_no_decision_count"] = provisional["unknown_no_decision_count"]
    calibrated["calibration_source"] = "validation only"
    return calibrated
