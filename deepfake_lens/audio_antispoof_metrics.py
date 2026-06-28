from __future__ import annotations

from typing import Final

from .audio_readiness import (
    AUDIO_L3_MAX_EER,
    AUDIO_L3_MIN_NEGATIVE,
    AUDIO_L3_MIN_POSITIVE,
    AUDIO_L4_MAX_EER,
    AUDIO_L4_MIN_NEGATIVE,
    AUDIO_L4_MIN_POSITIVE,
)
from .json_types import JsonObject, float_value, int_value, object_value


AUDIO_ANTISPOOF_BENCHMARK_VERSION: Final = "audio-anti-spoof-benchmark-v1"
AUDIO_ANTISPOOF_PROFILE_VERSION: Final = "audio-anti-spoof-model-profile-v1"


def build_audio_anti_spoof_benchmark(rows: list[JsonObject], *, threshold: int) -> JsonObject:
    pairs = _pairs(rows)
    confusion = _confusion(pairs, threshold)
    rates = _rates(confusion)
    equal_error_rate = _equal_error_rate(pairs)
    positives = sum(1 for _, truth in pairs if truth)
    negatives = sum(1 for _, truth in pairs if not truth)
    condition_metrics = _group_metrics(_condition_groups(rows), threshold)
    codec_metrics = _group_metrics(_codec_channel_groups(rows), threshold)
    return {
        "version": AUDIO_ANTISPOOF_BENCHMARK_VERSION,
        "evidence_scope": "speech spoof/deepfake anti-spoof held-out evaluation",
        "threshold": threshold,
        "samples": len(pairs),
        "positive": positives,
        "negative": negatives,
        "positive_samples": positives,
        "negative_samples": negatives,
        "confusion": confusion,
        "false_positive_rate": rates["false_positive_rate"],
        "false_negative_rate": rates["false_negative_rate"],
        "equal_error_rate": equal_error_rate,
        "metrics": {
            "eer": equal_error_rate,
            "equal_error_rate": equal_error_rate,
            "false_positive_rate": rates["false_positive_rate"],
            "false_negative_rate": rates["false_negative_rate"],
        },
        "condition_metrics": condition_metrics,
        "codec_channel_metrics": codec_metrics,
        "model_profile_gate": _model_profile_gate(rows),
        "claim_gate": _claim_gate(positives, negatives, equal_error_rate, rates, codec_metrics),
        "limitations": [
            "Manifest labels are evaluation ground truth only when license, checksum, split, and label-source gates are trustworthy.",
            "Audio spoof detection remains sensitive to language, speaker, codec, noise, replay, and short-clip shifts.",
        ],
    }


def build_audio_anti_spoof_model_profile(row: JsonObject) -> JsonObject:
    profile = object_value(row.get("profile_evidence"))
    available = bool(profile.get("available"))
    score = int_value(row.get("score"))
    status = "available" if available else "unsupported"
    if not available and profile.get("failure_code"):
        status = "unsupported"
    return {
        "version": AUDIO_ANTISPOOF_PROFILE_VERSION,
        "status": status,
        "available": available,
        "model": str(profile.get("model") or ""),
        "failure_code": str(profile.get("failure_code") or ""),
        "calibrated_score": round(score / 100.0, 6),
        "missing_runtime_behavior": "unsupported",
        "score_contribution_allowed": available,
    }


def audio_condition_tags(manifest: JsonObject) -> list[str]:
    noise = str(manifest.get("noise_condition") or "").lower()
    replay = str(manifest.get("replay_condition") or "").lower()
    codec = str(manifest.get("codec_name") or "").lower()
    duration = float_value(manifest.get("segment_duration_seconds"))
    tags: list[str] = []
    if noise and noise not in {"clean", "none", "no_noise", "unknown"}:
        tags.append("noisy")
    if replay and replay not in {"none", "no", "clean", "unknown"}:
        tags.append("replayed")
    if any(marker in codec for marker in ("mp3", "aac", "opus", "ogg", "m4a")):
        tags.append("compressed")
    if 0 < duration < 1.0:
        tags.append("short_clip")
    if not tags or (noise in {"clean", "none"} and "replayed" not in tags and "compressed" not in tags):
        tags.insert(0, "clean")
    return list(dict.fromkeys(tags))


def _pairs(rows: list[JsonObject]) -> list[tuple[int, bool]]:
    pairs: list[tuple[int, bool]] = []
    for row in rows:
        label = str(row.get("ground_truth_label") or "")
        if label == "spoof":
            pairs.append((int_value(row.get("score")), True))
        elif label == "bonafide":
            pairs.append((int_value(row.get("score")), False))
    return pairs


def _confusion(pairs: list[tuple[int, bool]], threshold: int) -> JsonObject:
    return {
        "true_positive": sum(1 for score, truth in pairs if truth and score >= threshold),
        "false_negative": sum(1 for score, truth in pairs if truth and score < threshold),
        "false_positive": sum(1 for score, truth in pairs if not truth and score >= threshold),
        "true_negative": sum(1 for score, truth in pairs if not truth and score < threshold),
    }


def _rates(confusion: JsonObject) -> JsonObject:
    fp = int_value(confusion.get("false_positive"))
    tn = int_value(confusion.get("true_negative"))
    fn = int_value(confusion.get("false_negative"))
    tp = int_value(confusion.get("true_positive"))
    return {
        "false_positive_rate": fp / (fp + tn) if fp + tn else None,
        "false_negative_rate": fn / (fn + tp) if fn + tp else None,
    }


def _equal_error_rate(pairs: list[tuple[int, bool]]) -> float | None:
    if not any(truth for _, truth in pairs) or not any(not truth for _, truth in pairs):
        return None
    best_gap = 1.0
    best_eer = 1.0
    for threshold in range(0, 102):
        rates = _rates(_confusion(pairs, threshold))
        fpr = _rate(rates.get("false_positive_rate"))
        fnr = _rate(rates.get("false_negative_rate"))
        gap = abs(fpr - fnr)
        if gap < best_gap:
            best_gap = gap
            best_eer = (fpr + fnr) / 2.0
    return best_eer


def _condition_groups(rows: list[JsonObject]) -> dict[str, list[tuple[int, bool]]]:
    groups: dict[str, list[tuple[int, bool]]] = {}
    for row in rows:
        pair = _row_pair(row)
        if pair is None:
            continue
        for tag in audio_condition_tags(object_value(row.get("audio_manifest"))):
            groups.setdefault(tag, []).append(pair)
    return groups


def _codec_channel_groups(rows: list[JsonObject]) -> dict[str, list[tuple[int, bool]]]:
    groups: dict[str, list[tuple[int, bool]]] = {}
    for row in rows:
        pair = _row_pair(row)
        manifest = object_value(row.get("audio_manifest"))
        if pair is None or not manifest:
            continue
        key = f"{manifest.get('codec_name') or 'unknown'}|channels={manifest.get('channels') or 'unknown'}"
        groups.setdefault(key, []).append(pair)
    return groups


def _row_pair(row: JsonObject) -> tuple[int, bool] | None:
    label = str(row.get("ground_truth_label") or "")
    if label == "spoof":
        return int_value(row.get("score")), True
    if label == "bonafide":
        return int_value(row.get("score")), False
    return None


def _group_metrics(groups: dict[str, list[tuple[int, bool]]], threshold: int) -> JsonObject:
    result: JsonObject = {}
    for key, pairs in sorted(groups.items()):
        confusion = _confusion(pairs, threshold)
        result[key] = {"samples": len(pairs), "confusion": confusion, **_rates(confusion)}
    return result


def _model_profile_gate(rows: list[JsonObject]) -> JsonObject:
    profiles = [object_value(row.get("anti_spoof_model_profile")) for row in rows]
    available_count = sum(1 for row in profiles if row.get("available"))
    unsupported_count = sum(1 for row in profiles if row.get("status") == "unsupported")
    return {
        "available_count": available_count,
        "unsupported_count": unsupported_count,
        "missing_runtime_behavior": "unsupported",
        "score_contribution_allowed": available_count > 0,
    }


def _claim_gate(positive: int, negative: int, eer: float | None, rates: JsonObject, codec_metrics: JsonObject) -> JsonObject:
    codec_passed = bool(codec_metrics) and all(_rate(object_value(row).get("false_positive_rate")) <= 0.10 for row in codec_metrics.values())
    if positive >= AUDIO_L4_MIN_POSITIVE and negative >= AUDIO_L4_MIN_NEGATIVE and eer is not None and eer <= AUDIO_L4_MAX_EER:
        ceiling = "L4_candidate"
    elif positive >= AUDIO_L3_MIN_POSITIVE and negative >= AUDIO_L3_MIN_NEGATIVE and eer is not None and eer <= AUDIO_L3_MAX_EER:
        ceiling = "L3_candidate"
    elif positive or negative:
        ceiling = "sample-only"
    else:
        ceiling = "unsupported"
    return {
        "claim_ceiling": ceiling,
        "L3_requirements": {
            "spoof": AUDIO_L3_MIN_POSITIVE,
            "bonafide": AUDIO_L3_MIN_NEGATIVE,
            "max_equal_error_rate": AUDIO_L3_MAX_EER,
        },
        "L4_requirements": {
            "spoof": AUDIO_L4_MIN_POSITIVE,
            "bonafide": AUDIO_L4_MIN_NEGATIVE,
            "max_equal_error_rate": AUDIO_L4_MAX_EER,
            "codec_channel_robustness": "reported_when_available",
        },
        "codec_channel_robustness_passed": codec_passed,
        "false_positive_rate": rates.get("false_positive_rate"),
        "false_negative_rate": rates.get("false_negative_rate"),
    }


def _rate(value: object) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 1.0
