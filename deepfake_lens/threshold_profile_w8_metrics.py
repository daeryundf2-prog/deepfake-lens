from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .json_types import float_value

JsonObject = dict[str, object]
CI_METRICS = ("fpr", "fnr", "recall", "precision", "auroc", "ap", "eer", "ece", "brier")


@dataclass(frozen=True, slots=True)
class ScoreRow:
    score: float
    label: bool
    split: str
    artifact_hash: str


def metrics(rows: Sequence[ScoreRow], threshold: int) -> JsonObject:
    tp = sum(1 for row in rows if row.score >= threshold and row.label)
    fp = sum(1 for row in rows if row.score >= threshold and not row.label)
    tn = sum(1 for row in rows if row.score < threshold and not row.label)
    fn = sum(1 for row in rows if row.score < threshold and row.label)
    fpr = fp / max(1, fp + tn)
    fnr = fn / max(1, fn + tp)
    ece = _expected_calibration_error(rows)
    return {
        "threshold": threshold,
        "samples": len(rows),
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": tp / max(1, tp + fp),
        "recall": tp / max(1, tp + fn),
        "fpr": fpr,
        "false_positive_rate": fpr,
        "fnr": fnr,
        "false_negative_rate": fnr,
        "auroc": _auroc(rows),
        "ap": _average_precision(rows),
        "eer": _equal_error_rate(rows),
        "ece": ece,
        "expected_calibration_error": ece,
        "brier_score": _brier_score(rows),
        "reliability_bins": _reliability_bins(rows),
    }


def confidence_intervals(rows: Sequence[ScoreRow], threshold: int) -> JsonObject:
    positives = sum(1 for row in rows if row.label)
    negatives = len(rows) - positives
    if positives < 10 or negatives < 10:
        return {
            "status": "insufficient_samples",
            "positive_samples": positives,
            "negative_samples": negatives,
            "minimum_per_class": 10,
            "blockers": ["insufficient_ci_samples"],
            **{metric: _unavailable_interval() for metric in CI_METRICS},
        }
    rng = random.Random(_canonical_sha256([row_json(row) for row in rows])[:16])
    samples: dict[str, list[float]] = {metric: [] for metric in CI_METRICS}
    for _ in range(80):
        sampled = [rows[rng.randrange(len(rows))] for _ in rows]
        sampled_metrics = metrics(sampled, threshold)
        for metric in CI_METRICS:
            samples[metric].append(_metric_value(sampled_metrics, metric))
    intervals: JsonObject = {
        "status": "computed",
        "positive_samples": positives,
        "negative_samples": negatives,
        "iterations": 80,
        "blockers": [],
    }
    for metric, values in samples.items():
        intervals[metric] = _interval(values)
    return intervals


def row_json(row: ScoreRow) -> JsonObject:
    return {"score": row.score, "label": row.label, "split": row.split, "artifact_hash": row.artifact_hash}


def _auroc(rows: Sequence[ScoreRow]) -> float:
    positives = [row.score for row in rows if row.label]
    negatives = [row.score for row in rows if not row.label]
    if not positives or not negatives:
        return 0.0
    wins = sum(1.0 if positive > negative else 0.5 if positive == negative else 0.0 for positive in positives for negative in negatives)
    return wins / (len(positives) * len(negatives))


def _average_precision(rows: Sequence[ScoreRow]) -> float:
    positives = sum(1 for row in rows if row.label)
    if positives == 0:
        return 0.0
    true_positives = 0
    precision_sum = 0.0
    for index, row in enumerate(sorted(rows, key=lambda item: item.score, reverse=True), start=1):
        if row.label:
            true_positives += 1
            precision_sum += true_positives / index
    return precision_sum / positives


def _equal_error_rate(rows: Sequence[ScoreRow]) -> float:
    positives = [row.score for row in rows if row.label]
    negatives = [row.score for row in rows if not row.label]
    if not positives or not negatives:
        return 1.0
    best_gap = 1.0
    best_eer = 1.0
    for threshold in range(0, 102):
        fnr = sum(1 for score in positives if score < threshold) / len(positives)
        fpr = sum(1 for score in negatives if score >= threshold) / len(negatives)
        gap = abs(fnr - fpr)
        if gap < best_gap:
            best_gap = gap
            best_eer = (fnr + fpr) / 2.0
    return best_eer


def _expected_calibration_error(rows: Sequence[ScoreRow]) -> float:
    if not rows:
        return 1.0
    error = 0.0
    for index in range(10):
        low = index / 10
        high = (index + 1) / 10
        bucket = [row for row in rows if low <= row.score / 100.0 < high or (index == 9 and row.score == 100)]
        if bucket:
            mean_confidence = sum(row.score / 100.0 for row in bucket) / len(bucket)
            empirical_accuracy = sum(1 for row in bucket if row.label) / len(bucket)
            error += (len(bucket) / len(rows)) * abs(empirical_accuracy - mean_confidence)
    return error


def _brier_score(rows: Sequence[ScoreRow]) -> float:
    if not rows:
        return 1.0
    return sum(((row.score / 100.0) - (1.0 if row.label else 0.0)) ** 2 for row in rows) / len(rows)


def _reliability_bins(rows: Sequence[ScoreRow]) -> list[JsonObject]:
    bins: list[JsonObject] = []
    for index in range(10):
        low = index / 10
        high = (index + 1) / 10
        bucket = [row for row in rows if low <= row.score / 100.0 < high or (index == 9 and row.score == 100)]
        if not bucket:
            bins.append({"bin": index, "low": low, "high": high, "samples": 0})
            continue
        confidence = sum(row.score / 100.0 for row in bucket) / len(bucket)
        positive_rate = sum(1 for row in bucket if row.label) / len(bucket)
        bins.append(
            {
                "bin": index,
                "low": low,
                "high": high,
                "samples": len(bucket),
                "mean_confidence": confidence,
                "positive_rate": positive_rate,
                "gap": abs(positive_rate - confidence),
            }
        )
    return bins


def _interval(values: Sequence[float]) -> JsonObject:
    ordered = sorted(values)
    low = ordered[max(0, round((len(ordered) - 1) * 0.025))]
    high = ordered[min(len(ordered) - 1, round((len(ordered) - 1) * 0.975))]
    return {"estimate": sum(ordered) / len(ordered), "lower": low, "upper": high}


def _unavailable_interval() -> JsonObject:
    return {"status": "insufficient_samples", "available": False, "blockers": ["insufficient_ci_samples"]}


def _metric_value(payload: Mapping[str, object], metric: str) -> float:
    if metric == "brier":
        return float_value(payload.get("brier_score"))
    return float_value(payload.get(metric))


def _canonical_sha256(payload: object) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(body).hexdigest()
