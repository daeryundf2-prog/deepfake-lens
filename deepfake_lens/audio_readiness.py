from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from .json_types import JsonObject, int_value, object_list, object_rows, object_value


AUDIO_L3_MIN_POSITIVE: Final = 100
AUDIO_L3_MIN_NEGATIVE: Final = 100
AUDIO_L3_MAX_EER: Final = 0.20
AUDIO_L4_MIN_POSITIVE: Final = 500
AUDIO_L4_MIN_NEGATIVE: Final = 500
AUDIO_L4_MAX_EER: Final = 0.15


@dataclass(frozen=True, slots=True)
class AudioGateEvidence:
    positive_samples: int
    negative_samples: int
    total_samples: int
    equal_error_rate: float | None
    source: str

    def passes_l3(self) -> bool:
        return (
            self.positive_samples >= AUDIO_L3_MIN_POSITIVE
            and self.negative_samples >= AUDIO_L3_MIN_NEGATIVE
            and self.equal_error_rate is not None
            and self.equal_error_rate <= AUDIO_L3_MAX_EER
        )

    def passes_l4(self) -> bool:
        return (
            self.positive_samples >= AUDIO_L4_MIN_POSITIVE
            and self.negative_samples >= AUDIO_L4_MIN_NEGATIVE
            and self.equal_error_rate is not None
            and self.equal_error_rate <= AUDIO_L4_MAX_EER
        )

    def l3_blockers(self) -> tuple[str, ...]:
        blockers: list[str] = []
        if self.positive_samples < AUDIO_L3_MIN_POSITIVE:
            blockers.append("positive_samples_below_100")
        if self.negative_samples < AUDIO_L3_MIN_NEGATIVE:
            blockers.append("negative_samples_below_100")
        if self.equal_error_rate is None:
            blockers.append("equal_error_rate_missing")
        elif self.equal_error_rate > AUDIO_L3_MAX_EER:
            blockers.append("equal_error_rate_above_0.20")
        return tuple(blockers)


def audio_gate_evidence(payload: JsonObject) -> AudioGateEvidence:
    direct = _payload_evidence(payload, source="audio_payload")
    row_evidence = [_payload_evidence(row, source="benchmark_row") for row in object_rows(payload.get("rows"))]
    best_row = max(row_evidence, key=lambda item: item.total_samples, default=None)
    if best_row is not None and best_row.total_samples > direct.total_samples:
        return best_row
    return direct


def audio_sample_count(payload: JsonObject) -> int:
    return audio_gate_evidence(payload).total_samples


def _payload_evidence(payload: JsonObject, *, source: str) -> AudioGateEvidence:
    anti_spoof = object_value(payload.get("anti_spoof_benchmark"))
    audio_summary = object_value(payload.get("audio_summary"))
    metric_output = object_value(payload.get("metric_output"))
    summary = object_value(payload.get("summary"))
    summary_metric_output = object_value(summary.get("metric_output"))
    metrics = object_value(payload.get("metrics"))
    positive = _positive_count(payload, anti_spoof, audio_summary, metric_output, summary_metric_output, metrics, summary)
    negative = _negative_count(payload, anti_spoof, audio_summary, metric_output, summary_metric_output, metrics, summary)
    total = max(
        positive + negative,
        _total_count(payload, anti_spoof, audio_summary, metric_output, summary_metric_output, summary),
    )
    return AudioGateEvidence(
        positive_samples=positive,
        negative_samples=negative,
        total_samples=total,
        equal_error_rate=_equal_error_rate(payload, anti_spoof, audio_summary, metric_output, summary_metric_output, metrics),
        source=source,
    )


def _positive_count(*payloads: JsonObject) -> int:
    return _first_count(
        payloads,
        direct_keys=("positive_samples", "spoof_samples", "positive", "spoof"),
        count_keys=("positive", "spoof"),
    )


def _negative_count(*payloads: JsonObject) -> int:
    return _first_count(
        payloads,
        direct_keys=("negative_samples", "bona_fide_samples", "bonafide_samples", "bona_fide", "bonafide", "negative"),
        count_keys=("negative", "bona_fide", "bonafide"),
    )


def _first_count(payloads: tuple[JsonObject, ...], *, direct_keys: tuple[str, ...], count_keys: tuple[str, ...]) -> int:
    for payload in payloads:
        direct = _first_direct_count(payload, direct_keys)
        if direct:
            return direct
        nested = _first_nested_count(payload, count_keys)
        if nested:
            return nested
    return 0


def _first_direct_count(payload: JsonObject, keys: tuple[str, ...]) -> int:
    for key in keys:
        value = int_value(payload.get(key))
        if value:
            return value
    return 0


def _first_nested_count(payload: JsonObject, keys: tuple[str, ...]) -> int:
    containers = (
        object_value(payload.get("sample_counts")),
        object_value(object_value(payload.get("claim_gate")).get("current_counts")),
    )
    for container in containers:
        count = _first_direct_count(container, keys)
        if count:
            return count
        by_label = object_value(container.get("by_label"))
        count = _first_direct_count(by_label, keys)
        if count:
            return count
    return 0


def _total_count(*payloads: JsonObject) -> int:
    counts: list[int] = []
    for payload in payloads:
        counts.extend(
            [
                int_value(payload.get("samples")),
                int_value(payload.get("total")),
                int_value(payload.get("count")),
                int_value(object_value(payload.get("sample_counts")).get("total")),
                int_value(object_value(payload.get("summary")).get("count")),
                len(object_list(payload.get("items"))),
            ]
        )
        media_counts = object_value(object_value(object_value(payload.get("sample_counts")).get("by_media_type")).get("audio"))
        counts.append(int_value(media_counts.get("total")))
    return max(counts, default=0)


def _equal_error_rate(*payloads: JsonObject) -> float | None:
    for payload in payloads:
        value = _float_or_none(payload.get("equal_error_rate"))
        if value is not None:
            return value
        metrics = object_value(payload.get("metrics"))
        value = _first_float(metrics.get("eer"), metrics.get("equal_error_rate"))
        if value is not None:
            return value
        spoof_metrics = object_value(payload.get("spoof_metrics"))
        value = _first_float(spoof_metrics.get("equal_error_rate"), spoof_metrics.get("eer"))
        if value is not None:
            return value
    return None


def _first_float(*values: object) -> float | None:
    for value in values:
        parsed = _float_or_none(value)
        if parsed is not None:
            return parsed
    return None


def _float_or_none(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None
