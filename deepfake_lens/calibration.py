from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


DEFAULT_THRESHOLD = 67
DEFAULT_TARGET_FALSE_POSITIVE_RATES = (0.10, 0.05, 0.02)


@dataclass(frozen=True)
class CalibrationProfile:
    version: str
    threshold: int
    target_false_positive_rate: float
    metrics: dict[str, float | int | None]

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def load_calibration(path: Path | str | None) -> CalibrationProfile | None:
    if path is None:
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    threshold = payload.get("threshold")
    if not isinstance(threshold, (int, float)):
        return None
    return CalibrationProfile(
        version=str(payload.get("version", "calibration-v1")),
        threshold=max(0, min(100, int(round(float(threshold))))),
        target_false_positive_rate=float(payload.get("target_false_positive_rate", 0.05) or 0.05),
        metrics=payload.get("metrics", {}) if isinstance(payload.get("metrics"), dict) else {},
    )


def write_calibration(path: Path | str, profile: CalibrationProfile) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(profile.to_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def calibrate_threshold(scores: list[tuple[int, bool]], *, target_false_positive_rate: float = 0.05) -> CalibrationProfile:
    if not scores:
        return CalibrationProfile("calibration-v1", DEFAULT_THRESHOLD, target_false_positive_rate, {"samples": 0})
    best_threshold = DEFAULT_THRESHOLD
    best_recall = -1.0
    found_threshold = False
    for threshold in range(0, 101):
        metrics = binary_metrics(scores, threshold)
        fpr = float(metrics["false_positive_rate"])
        recall = float(metrics["recall"])
        if fpr <= target_false_positive_rate and recall > best_recall:
            best_threshold = threshold
            best_recall = recall
            found_threshold = True
    if not found_threshold:
        best_threshold = 101
    return CalibrationProfile("calibration-v1", best_threshold, target_false_positive_rate, quality_metrics(scores, best_threshold))


def threshold_operating_points(
    scores: list[tuple[int, bool]],
    *,
    target_false_positive_rates: tuple[float, ...] = DEFAULT_TARGET_FALSE_POSITIVE_RATES,
) -> list[dict[str, object]]:
    points = []
    for target_fpr in target_false_positive_rates:
        profile = calibrate_threshold(scores, target_false_positive_rate=target_fpr)
        points.append(
            {
                "target_false_positive_rate": target_fpr,
                "threshold": profile.threshold,
                "metrics": profile.metrics,
            }
        )
    return points


def score_distribution(scores: list[tuple[int, bool]]) -> dict[str, object]:
    positives = sorted(score for score, positive in scores if positive)
    negatives = sorted(score for score, positive in scores if not positive)
    return {
        "samples": len(scores),
        "positive_samples": len(positives),
        "negative_samples": len(negatives),
        "positive": _distribution_summary(positives),
        "negative": _distribution_summary(negatives),
    }


def calibration_readiness(scores: list[tuple[int, bool]], metrics: dict[str, float | int | None]) -> dict[str, object]:
    positives = sum(1 for _, positive in scores if positive)
    negatives = sum(1 for _, positive in scores if not positive)
    issues: list[str] = []
    if positives < 20:
        issues.append("positive_sample_count_below_20")
    if negatives < 20:
        issues.append("negative_sample_count_below_20")
    if metrics.get("auroc") is None:
        issues.append("missing_auroc")
    elif float(metrics.get("auroc") or 0.0) < 0.70:
        issues.append("auroc_below_0_70")
    if metrics.get("average_precision") is None:
        issues.append("missing_average_precision")
    elif float(metrics.get("average_precision") or 0.0) < 0.70:
        issues.append("average_precision_below_0_70")
    if float(metrics.get("recall") or 0.0) < 0.50:
        issues.append("recall_below_0_50_at_selected_threshold")
    return {
        "status": "claimable_calibration" if not issues else "limited_calibration",
        "issues": issues,
        "positive_samples": positives,
        "negative_samples": negatives,
    }


def binary_metrics(scores: list[tuple[int, bool]], threshold: int) -> dict[str, float | int]:
    tp = fp = tn = fn = 0
    for score, positive in scores:
        predicted = score >= threshold
        if predicted and positive:
            tp += 1
        elif predicted and not positive:
            fp += 1
        elif not predicted and positive:
            fn += 1
        else:
            tn += 1
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    accuracy = (tp + tn) / max(1, len(scores))
    false_positive_rate = fp / max(1, fp + tn)
    false_negative_rate = fn / max(1, fn + tp)
    return {
        "threshold": threshold,
        "samples": len(scores),
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": precision,
        "recall": recall,
        "accuracy": accuracy,
        "false_positive_rate": false_positive_rate,
        "false_negative_rate": false_negative_rate,
    }


def auroc(scores: list[tuple[int, bool]]) -> float | None:
    positives = [score for score, positive in scores if positive]
    negatives = [score for score, positive in scores if not positive]
    if not positives or not negatives:
        return None
    wins = 0.0
    total = len(positives) * len(negatives)
    for positive_score in positives:
        for negative_score in negatives:
            if positive_score > negative_score:
                wins += 1.0
            elif positive_score == negative_score:
                wins += 0.5
    return wins / total


def average_precision(scores: list[tuple[int, bool]]) -> float | None:
    positives = sum(1 for _, positive in scores if positive)
    if positives == 0:
        return None
    ranked = sorted(scores, key=lambda item: item[0], reverse=True)
    true_positives = 0
    precision_sum = 0.0
    for index, (_, positive) in enumerate(ranked, start=1):
        if not positive:
            continue
        true_positives += 1
        precision_sum += true_positives / index
    return precision_sum / positives


def tpr_at_fpr(scores: list[tuple[int, bool]], max_false_positive_rate: float) -> float | None:
    positives = sum(1 for _, positive in scores if positive)
    negatives = sum(1 for _, positive in scores if not positive)
    if positives == 0 or negatives == 0:
        return None
    best_recall = 0.0
    for threshold in range(0, 102):
        metrics = binary_metrics(scores, threshold)
        if float(metrics["false_positive_rate"]) <= max_false_positive_rate:
            best_recall = max(best_recall, float(metrics["recall"]))
    return best_recall


def expected_calibration_error(scores: list[tuple[int, bool]], *, bins: int = 10) -> float | None:
    if not scores:
        return None
    bins = max(1, int(bins))
    total = len(scores)
    error = 0.0
    for index in range(bins):
        low = index / bins
        high = (index + 1) / bins
        bucket = []
        for score, positive in scores:
            confidence = max(0.0, min(1.0, score / 100.0))
            if low <= confidence < high or (index == bins - 1 and confidence == 1.0):
                bucket.append((confidence, positive))
        if not bucket:
            continue
        mean_confidence = sum(confidence for confidence, _ in bucket) / len(bucket)
        empirical_accuracy = sum(1 for _, positive in bucket if positive) / len(bucket)
        error += (len(bucket) / total) * abs(empirical_accuracy - mean_confidence)
    return error


def brier_score(scores: list[tuple[int, bool]]) -> float | None:
    if not scores:
        return None
    return sum(((max(0.0, min(1.0, score / 100.0))) - (1.0 if positive else 0.0)) ** 2 for score, positive in scores) / len(scores)


def quality_metrics(scores: list[tuple[int, bool]], threshold: int) -> dict[str, float | int | None]:
    metrics: dict[str, float | int | None] = dict(binary_metrics(scores, threshold))
    metrics["auroc"] = auroc(scores)
    metrics["average_precision"] = average_precision(scores)
    metrics["tpr_at_fpr_1pct"] = tpr_at_fpr(scores, 0.01)
    metrics["tpr_at_fpr_5pct"] = tpr_at_fpr(scores, 0.05)
    metrics["tpr_at_fpr_10pct"] = tpr_at_fpr(scores, 0.10)
    metrics["expected_calibration_error"] = expected_calibration_error(scores)
    metrics["brier_score"] = brier_score(scores)
    return metrics


def _distribution_summary(values: list[int]) -> dict[str, int | float | None]:
    if not values:
        return {"min": None, "p25": None, "median": None, "p75": None, "max": None, "mean": None}
    return {
        "min": values[0],
        "p25": _percentile(values, 0.25),
        "median": _percentile(values, 0.50),
        "p75": _percentile(values, 0.75),
        "max": values[-1],
        "mean": sum(values) / len(values),
    }


def _percentile(values: list[int], percentile: float) -> int:
    if not values:
        return 0
    index = round((len(values) - 1) * max(0.0, min(1.0, percentile)))
    return values[int(index)]
