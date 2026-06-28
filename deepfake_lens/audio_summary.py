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
from .json_types import JsonObject, int_value, object_value, string_list


AUDIO_TRIAGE_SCOPE: Final = "speech spoof/deepfake triage"
AUDIO_METRIC_VERSION: Final = "audio-spoof-metric-output-v1"
SPOOF_CLASSES: Final = ("generated_speech", "voice_conversion", "replay_spoof", "edited_transcoded")
BONAFIDE_CLASS: Final = "bonafide_or_inconclusive"
MIN_AUDIO_L3_POSITIVE: Final = AUDIO_L3_MIN_POSITIVE
MIN_AUDIO_L3_NEGATIVE: Final = AUDIO_L3_MIN_NEGATIVE
MIN_AUDIO_L4_POSITIVE: Final = AUDIO_L4_MIN_POSITIVE
MIN_AUDIO_L4_NEGATIVE: Final = AUDIO_L4_MIN_NEGATIVE


def build_audio_report_summary(rows: list[JsonObject], *, threshold: int, max_analysis_seconds: float) -> JsonObject:
    scores = [int_value(row.get("score")) for row in rows]
    sample_counts = _audio_sample_counts(rows)
    codec_notes = _audio_codec_notes(rows)
    metric_output = build_audio_metric_output(rows, threshold=threshold)
    claim_gate = object_value(metric_output.get("claim_gate"))
    claim_ceiling = str(claim_gate.get("claim_ceiling") or "unsupported")
    return {
        "count": len(rows),
        "analyzed": sum(1 for row in rows if row.get("signal") or row.get("metadata")),
        "ai_or_suspicious": sum(1 for score in scores if score >= threshold),
        "max_score": max(scores) if scores else 0,
        "threshold": threshold,
        "max_analysis_seconds": max_analysis_seconds,
        "claim_ceiling": claim_ceiling,
        "sample_counts": sample_counts,
        "codec_notes": codec_notes,
        "taxonomy_classes": sample_counts.get("classes", {}),
        "evidence_scope": AUDIO_TRIAGE_SCOPE,
        "metric_output": metric_output,
        "claim_requirements": {
            "L3": {
                "positive": MIN_AUDIO_L3_POSITIVE,
                "negative": MIN_AUDIO_L3_NEGATIVE,
                "max_equal_error_rate": AUDIO_L3_MAX_EER,
                "calibrated_false_positive_threshold": True,
            },
            "L4": {
                "positive": MIN_AUDIO_L4_POSITIVE,
                "negative": MIN_AUDIO_L4_NEGATIVE,
                "max_equal_error_rate": AUDIO_L4_MAX_EER,
                "codec_channel_robustness": "reported_when_available",
            },
            "current_basis": "speech_spoof_deepfake_triage_smoke" if rows else "no_supported_audio",
        },
    }


def build_audio_metric_output(rows: list[JsonObject], *, threshold: int) -> JsonObject:
    pairs = _labeled_score_pairs(rows)
    confusion = _confusion_for_threshold(pairs, threshold)
    rates = _rates(confusion)
    equal_error_rate = _equal_error_rate(pairs)
    sample_counts = _audio_sample_counts(rows)
    return {
        "version": AUDIO_METRIC_VERSION,
        "evidence_scope": AUDIO_TRIAGE_SCOPE,
        "threshold": threshold,
        "equal_error_rate": equal_error_rate,
        "false_positive_rate": rates["false_positive_rate"],
        "false_negative_rate": rates["false_negative_rate"],
        "confusion": confusion,
        "codec_channel_breakdown": _codec_channel_breakdown(rows, threshold),
        "claim_gate": _claim_gate(sample_counts, equal_error_rate, rates),
        "notes": [
            "Metrics infer bona fide/spoof labels from local taxonomy or held-out manifests; stronger claims require ASVspoof-style held-out labels.",
            "This is speech spoof/deepfake triage, not legal certainty or exact voice-generator attribution.",
        ],
    }


def _labeled_score_pairs(rows: list[JsonObject]) -> list[tuple[int, bool]]:
    pairs: list[tuple[int, bool]] = []
    for row in rows:
        audio_class = str(row.get("evidence_class") or "")
        if audio_class in SPOOF_CLASSES:
            pairs.append((int_value(row.get("score")), True))
        elif audio_class == BONAFIDE_CLASS:
            pairs.append((int_value(row.get("score")), False))
    return pairs


def _confusion_for_threshold(pairs: list[tuple[int, bool]], threshold: int) -> JsonObject:
    true_positive = sum(1 for score, positive in pairs if positive and score >= threshold)
    false_negative = sum(1 for score, positive in pairs if positive and score < threshold)
    false_positive = sum(1 for score, positive in pairs if not positive and score >= threshold)
    true_negative = sum(1 for score, positive in pairs if not positive and score < threshold)
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "true_negative": true_negative,
        "false_negative": false_negative,
    }


def _rates(confusion: JsonObject) -> JsonObject:
    false_positive = int_value(confusion.get("false_positive"))
    true_negative = int_value(confusion.get("true_negative"))
    false_negative = int_value(confusion.get("false_negative"))
    true_positive = int_value(confusion.get("true_positive"))
    negative_total = false_positive + true_negative
    positive_total = false_negative + true_positive
    return {
        "false_positive_rate": false_positive / negative_total if negative_total else None,
        "false_negative_rate": false_negative / positive_total if positive_total else None,
    }


def _equal_error_rate(pairs: list[tuple[int, bool]]) -> float | None:
    positives = [score for score, positive in pairs if positive]
    negatives = [score for score, positive in pairs if not positive]
    if not positives or not negatives:
        return None
    best_gap = 1.0
    best_eer = 1.0
    for threshold in range(0, 102):
        confusion = _confusion_for_threshold(pairs, threshold)
        rates = _rates(confusion)
        fpr = _optional_rate(rates.get("false_positive_rate"))
        fnr = _optional_rate(rates.get("false_negative_rate"))
        gap = abs(fpr - fnr)
        if gap < best_gap:
            best_gap = gap
            best_eer = (fpr + fnr) / 2.0
    return best_eer


def _optional_rate(value: object) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 1.0


def _codec_channel_breakdown(rows: list[JsonObject], threshold: int) -> JsonObject:
    grouped: dict[str, list[tuple[int, bool]]] = {}
    for row in rows:
        audio_class = str(row.get("evidence_class") or "")
        if audio_class not in (*SPOOF_CLASSES, BONAFIDE_CLASS):
            continue
        grouped.setdefault(_codec_channel_key(row), []).append((int_value(row.get("score")), audio_class in SPOOF_CLASSES))
    result: JsonObject = {}
    for key, pairs in sorted(grouped.items()):
        confusion = _confusion_for_threshold(pairs, threshold)
        result[key] = {
            "samples": len(pairs),
            "positive": sum(1 for _, positive in pairs if positive),
            "negative": sum(1 for _, positive in pairs if not positive),
            "confusion": confusion,
            **_rates(confusion),
        }
    return result


def _codec_channel_key(row: JsonObject) -> str:
    codec = object_value(row.get("codec"))
    codec_name = str(codec.get("codec_name") or "unknown")
    channel_count = str(codec.get("channels") or "unknown")
    sample_rate = str(codec.get("sample_rate") or "unknown")
    return f"{codec_name}|channels={channel_count}|sample_rate={sample_rate}"


def _audio_sample_counts(rows: list[JsonObject]) -> JsonObject:
    classes: dict[str, int] = {}
    claim_ceilings: dict[str, int] = {}
    unsupported = 0
    for row in rows:
        audio_class = str(row.get("evidence_class") or "unknown")
        classes[audio_class] = classes.get(audio_class, 0) + 1
        claim_ceiling = str(row.get("claim_ceiling") or "sample-only")
        claim_ceilings[claim_ceiling] = claim_ceilings.get(claim_ceiling, 0) + 1
        if audio_class == "unsupported" or claim_ceiling == "unsupported":
            unsupported += 1
    positive = sum(classes.get(key, 0) for key in SPOOF_CLASSES)
    return {
        "total": len(rows),
        "positive": positive,
        "negative": classes.get(BONAFIDE_CLASS, 0),
        "unsupported": unsupported,
        "classes": dict(sorted(classes.items())),
        "claim_ceilings": dict(sorted(claim_ceilings.items())),
    }


def _audio_codec_notes(rows: list[JsonObject]) -> JsonObject:
    codecs: dict[str, int] = {}
    sample_rates: dict[str, int] = {}
    channels: dict[str, int] = {}
    parse_errors: list[str] = []
    replay_or_edit_notes: dict[str, int] = {}
    for row in rows:
        codec = object_value(row.get("codec"))
        codec_name = str(codec.get("codec_name") or "unknown")
        codecs[codec_name] = codecs.get(codec_name, 0) + 1
        sample_rate = str(codec.get("sample_rate") or "unknown")
        sample_rates[sample_rate] = sample_rates.get(sample_rate, 0) + 1
        channel_count = str(codec.get("channels") or "unknown")
        channels[channel_count] = channels.get(channel_count, 0) + 1
        parse_error = str(codec.get("parse_error") or "")
        if parse_error:
            parse_errors.append(parse_error[:160])
        for anomaly in string_list(row.get("metadata_anomalies")):
            replay_or_edit_notes[anomaly] = replay_or_edit_notes.get(anomaly, 0) + 1
        taxonomy = object_value(row.get("taxonomy"))
        if str(taxonomy.get("class") or "") == "replay_spoof":
            replay_or_edit_notes["replay_spoof_taxonomy"] = replay_or_edit_notes.get("replay_spoof_taxonomy", 0) + 1
    return {
        "codecs": dict(sorted(codecs.items())),
        "sample_rates": dict(sorted(sample_rates.items())),
        "channels": dict(sorted(channels.items())),
        "parse_errors": parse_errors,
        "replay_or_edit_notes": dict(sorted(replay_or_edit_notes.items())),
    }


def _claim_gate(sample_counts: JsonObject, equal_error_rate: float | None, rates: JsonObject) -> JsonObject:
    positive = int_value(sample_counts.get("positive"))
    negative = int_value(sample_counts.get("negative"))
    total = int_value(sample_counts.get("total"))
    if total == 0:
        claim_ceiling = "unsupported"
    elif _passes_l4(positive, negative, equal_error_rate):
        claim_ceiling = "L4_candidate"
    elif _passes_l3(positive, negative, equal_error_rate, rates):
        claim_ceiling = "L3_candidate"
    else:
        claim_ceiling = "sample-only"
    return {
        "claim_ceiling": claim_ceiling,
        "current_counts": {"positive": positive, "negative": negative, "total": total},
        "L3_requirements": {"positive": MIN_AUDIO_L3_POSITIVE, "negative": MIN_AUDIO_L3_NEGATIVE, "max_equal_error_rate": AUDIO_L3_MAX_EER},
        "L4_requirements": {"positive": MIN_AUDIO_L4_POSITIVE, "negative": MIN_AUDIO_L4_NEGATIVE, "max_equal_error_rate": AUDIO_L4_MAX_EER},
    }


def _passes_l3(positive: int, negative: int, equal_error_rate: float | None, rates: JsonObject) -> bool:
    if positive < MIN_AUDIO_L3_POSITIVE or negative < MIN_AUDIO_L3_NEGATIVE:
        return False
    fpr = rates.get("false_positive_rate")
    fnr = rates.get("false_negative_rate")
    if equal_error_rate is not None and equal_error_rate <= AUDIO_L3_MAX_EER:
        return True
    return _rate_at_or_below(fpr, 0.10) and _rate_at_or_below(fnr, 0.20)


def _passes_l4(positive: int, negative: int, equal_error_rate: float | None) -> bool:
    return positive >= MIN_AUDIO_L4_POSITIVE and negative >= MIN_AUDIO_L4_NEGATIVE and equal_error_rate is not None and equal_error_rate <= AUDIO_L4_MAX_EER


def _rate_at_or_below(value: object, threshold: float) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and float(value) <= threshold
