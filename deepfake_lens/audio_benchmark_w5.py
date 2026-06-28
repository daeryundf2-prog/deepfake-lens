from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeAlias

from .audio_readiness import AUDIO_L3_MAX_EER, AUDIO_L4_MAX_EER


JsonScalar: TypeAlias = str | int | float | bool | None
JsonValue: TypeAlias = JsonScalar | Mapping[str, "JsonValue"] | Sequence["JsonValue"]
JsonMap: TypeAlias = Mapping[str, JsonValue]
JsonDict: TypeAlias = dict[str, JsonValue]

VERSION: Final = "deepfake-lens-audio-benchmark-w5-v1"
ROBUSTNESS_KEYS: Final = ("mp3", "aac", "phone_band", "noise", "resampling", "mono_stereo", "truncation")


@dataclass(frozen=True, slots=True)
class AudioScoreRow:
    score: float
    spoof: bool
    lane: str
    source_dataset: str
    codec: str
    channel: str
    language: str
    robustness: tuple[str, ...]


def build_audio_benchmark_w5(rows: Sequence[JsonMap]) -> JsonDict:
    parsed_rows, malformed = _parse_rows(rows)
    lanes = {lane: _lane_report(lane, lane_rows) for lane, lane_rows in sorted(_group_by_lane(parsed_rows).items())}
    best_claim = _direct_audio_claim(lanes)
    return {
        "version": VERSION,
        "evidence_scope": "W5 audio spoof/deepfake held-out evaluation",
        "rows_received": len(rows),
        "rows_scored": len(parsed_rows),
        "malformed_rows": malformed,
        "lanes": lanes,
        "claim_gate": {
            "best_lane_claim": best_claim,
            "combined": {"claim_ceiling": "not_claimable", "reason": "direct and video-extracted audio lanes are gated separately"},
            "blockers": [] if best_claim in {"L3", "L4"} else ["missing_or_insufficient_lane_metrics"],
            "lane_claims": {lane: str(_mapping(report.get("claim_gate")).get("claim_ceiling", "unsupported")) for lane, report in sorted(lanes.items())},
        },
        "limitations": [
            "Audio extracted from video is not fused with direct audio for claim upgrades.",
            "L3/L4 require one single audio lane to satisfy count and EER gates.",
        ],
    }


def render_audio_robustness_markdown(report: JsonMap) -> str:
    lines = ["# W5 Audio Robustness", ""]
    lanes = _mapping(report.get("lanes"))
    for lane, raw_lane in sorted(lanes.items()):
        lane_report = _mapping(raw_lane)
        lines.extend([f"## Lane: {lane}", ""])
        lines.append(f"- Claim ceiling: `{_mapping(lane_report.get('claim_gate')).get('claim_ceiling', 'unsupported')}`")
        lines.append(f"- Samples: `{_mapping(lane_report.get('sample_counts')).get('total', 0)}`")
        for title, key in (
            ("Codec", "codec_breakdown"),
            ("Channel", "channel_breakdown"),
            ("Language", "language_breakdown"),
            ("Source dataset", "source_dataset_breakdown"),
            ("Robustness", "robustness_breakdown"),
        ):
            lines.extend(["", f"### {title}"])
            breakdown = _mapping(lane_report.get(key))
            if not breakdown:
                lines.append("- none reported")
            for name, raw_metric in sorted(breakdown.items()):
                metric = _mapping(raw_metric)
                lines.append(f"- `{name}`: samples={metric.get('total', 0)}, eer={metric.get('equal_error_rate')}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_audio_benchmark_w5(rows_path: Path, benchmark_path: Path, robustness_path: Path) -> JsonDict:
    payload = _mapping(json.loads(rows_path.read_text(encoding="utf-8")))
    rows = [_mapping(row) for row in _sequence(payload.get("rows"))]
    report = build_audio_benchmark_w5(rows)
    benchmark_path.parent.mkdir(parents=True, exist_ok=True)
    robustness_path.parent.mkdir(parents=True, exist_ok=True)
    benchmark_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    robustness_path.write_text(render_audio_robustness_markdown(report), encoding="utf-8")
    return report


def _parse_rows(rows: Sequence[JsonMap]) -> tuple[list[AudioScoreRow], int]:
    parsed: list[AudioScoreRow] = []
    malformed = 0
    for row in rows:
        parsed_row = _parse_row(row)
        if parsed_row is None:
            malformed += 1
        else:
            parsed.append(parsed_row)
    return parsed, malformed


def _parse_row(row: JsonMap) -> AudioScoreRow | None:
    score = _score(row.get("score"))
    label = str(row.get("ground_truth_label") or "").lower()
    if score is None or label not in {"spoof", "bonafide"}:
        return None
    manifest = _mapping(row.get("audio_manifest"))
    return AudioScoreRow(
        score=score,
        spoof=label == "spoof",
        lane=_lane(row, manifest),
        source_dataset=_text(row.get("source_dataset"), "unknown"),
        codec=_text(manifest.get("codec_name") or row.get("codec"), "unknown"),
        channel=_text(manifest.get("channels") or row.get("channels"), "unknown"),
        language=_text(manifest.get("language") or row.get("language"), "unknown"),
        robustness=_robustness(row, manifest),
    )


def _lane(row: JsonMap, manifest: JsonMap) -> str:
    lane = str(row.get("lane") or "").lower()
    if lane in {"direct_audio", "video_extracted_audio"}:
        return lane
    source_media = str(manifest.get("source_media_type") or row.get("source_media_type") or "").lower()
    extracted = bool(row.get("extracted_from_video") or manifest.get("extracted_from_video"))
    return "video_extracted_audio" if source_media == "video" or extracted else "direct_audio"


def _lane_report(lane: str, rows: Sequence[AudioScoreRow]) -> JsonDict:
    metrics = _metrics(rows)
    sample_counts = _counts(rows)
    claim_gate = _claim_gate(rows, metrics)
    return {
        "lane": lane,
        **metrics,
        "claim_ceiling": claim_gate["claim_ceiling"],
        "spoof_samples": sample_counts["spoof"],
        "bonafide_samples": sample_counts["bonafide"],
        "sample_counts": sample_counts,
        "threshold_profile": [_threshold_point(rows, step / 20.0) for step in range(21)],
        "claim_gate": claim_gate,
        "codec_breakdown": _breakdown(rows, "codec"),
        "channel_breakdown": _breakdown(rows, "channel"),
        "language_breakdown": _breakdown(rows, "language"),
        "source_dataset_breakdown": _breakdown(rows, "source_dataset"),
        "robustness_breakdown": _robustness_breakdown(rows),
    }


def _metrics(rows: Sequence[AudioScoreRow]) -> JsonDict:
    eer = _eer(rows)
    return {
        "equal_error_rate": eer,
        "eer": eer,
        "auroc": _auroc(rows),
        "average_precision": _average_precision(rows),
        "false_positive_rate": _threshold_point(rows, 0.5)["false_positive_rate"],
        "false_negative_rate": _threshold_point(rows, 0.5)["false_negative_rate"],
    }


def _claim_gate(rows: Sequence[AudioScoreRow], metrics: JsonMap) -> JsonDict:
    spoof = sum(1 for row in rows if row.spoof)
    bonafide = sum(1 for row in rows if not row.spoof)
    total = len(rows)
    complete_metrics = all(isinstance(metrics.get(key), int | float) for key in ("equal_error_rate", "auroc", "average_precision"))
    eer = metrics.get("equal_error_rate")
    if complete_metrics and isinstance(eer, int | float) and spoof >= 500 and bonafide >= 500 and eer <= AUDIO_L4_MAX_EER:
        ceiling = "L4"
    elif complete_metrics and isinstance(eer, int | float) and spoof >= 100 and bonafide >= 100 and eer <= AUDIO_L3_MAX_EER:
        ceiling = "L3"
    elif total:
        ceiling = "sample-only"
    else:
        ceiling = "unsupported"
    return {
        "claim_ceiling": ceiling,
        "requirements": {"L3": {"spoof": 100, "bonafide": 100, "max_eer": AUDIO_L3_MAX_EER}, "L4": {"spoof": 500, "bonafide": 500, "max_eer": AUDIO_L4_MAX_EER}},
        "blockers": [] if ceiling in {"L3", "L4"} else ["missing_or_insufficient_lane_metrics"],
    }


def _counts(rows: Sequence[AudioScoreRow]) -> JsonDict:
    spoof = sum(1 for row in rows if row.spoof)
    bonafide = sum(1 for row in rows if not row.spoof)
    return {"total": len(rows), "spoof": spoof, "bonafide": bonafide}


def _threshold_point(rows: Sequence[AudioScoreRow], threshold: float) -> JsonDict:
    fp = sum(1 for row in rows if not row.spoof and row.score >= threshold)
    tn = sum(1 for row in rows if not row.spoof and row.score < threshold)
    fn = sum(1 for row in rows if row.spoof and row.score < threshold)
    tp = sum(1 for row in rows if row.spoof and row.score >= threshold)
    return {
        "threshold": round(threshold, 4),
        "false_positive_rate": fp / (fp + tn) if fp + tn else None,
        "false_negative_rate": fn / (fn + tp) if fn + tp else None,
        "confusion": {"true_positive": tp, "false_negative": fn, "false_positive": fp, "true_negative": tn},
    }


def _eer(rows: Sequence[AudioScoreRow]) -> float | None:
    if not _has_both_classes(rows):
        return None
    best = min((_threshold_point(rows, step / 100.0) for step in range(101)), key=lambda point: abs(_rate(point["false_positive_rate"]) - _rate(point["false_negative_rate"])))
    return round((_rate(best["false_positive_rate"]) + _rate(best["false_negative_rate"])) / 2.0, 6)


def _auroc(rows: Sequence[AudioScoreRow]) -> float | None:
    positives = [row.score for row in rows if row.spoof]
    negatives = [row.score for row in rows if not row.spoof]
    if not positives or not negatives:
        return None
    wins = sum(1.0 if pos > neg else 0.5 if pos == neg else 0.0 for pos in positives for neg in negatives)
    return round(wins / (len(positives) * len(negatives)), 6)


def _average_precision(rows: Sequence[AudioScoreRow]) -> float | None:
    positives = sum(1 for row in rows if row.spoof)
    if positives == 0 or positives == len(rows):
        return None
    hits = 0
    precision_sum = 0.0
    for index, row in enumerate(sorted(rows, key=lambda item: item.score, reverse=True), start=1):
        if row.spoof:
            hits += 1
            precision_sum += hits / index
    return round(precision_sum / positives, 6)


def _breakdown(rows: Sequence[AudioScoreRow], field: str) -> JsonDict:
    groups: dict[str, list[AudioScoreRow]] = {}
    for row in rows:
        groups.setdefault(str(getattr(row, field)), []).append(row)
    return {key: {**_counts(group), **_metrics(group)} for key, group in sorted(groups.items())}


def _robustness_breakdown(rows: Sequence[AudioScoreRow]) -> JsonDict:
    groups: dict[str, list[AudioScoreRow]] = {}
    for row in rows:
        for key in row.robustness:
            groups.setdefault(key, []).append(row)
    return {key: {**_counts(group), **_metrics(group)} for key, group in sorted(groups.items())}


def _robustness(row: JsonMap, manifest: JsonMap) -> tuple[str, ...]:
    values = [str(manifest.get("robustness_condition") or row.get("robustness_condition") or "").lower(), str(manifest.get("codec_name") or "").lower()]
    return tuple(key for key in ROBUSTNESS_KEYS if any(key in value for value in values))


def _group_by_lane(rows: Sequence[AudioScoreRow]) -> dict[str, list[AudioScoreRow]]:
    groups: dict[str, list[AudioScoreRow]] = {}
    for row in rows:
        groups.setdefault(row.lane, []).append(row)
    return groups


def _best_claim(lanes: Iterable[JsonMap]) -> str:
    ranks = {"unsupported": 0, "sample-only": 1, "L3": 3, "L4": 4}
    return max((str(_mapping(lane.get("claim_gate")).get("claim_ceiling", "unsupported")) for lane in lanes), key=lambda claim: ranks.get(claim, 0), default="unsupported")


def _direct_audio_claim(lanes: Mapping[str, JsonMap]) -> str:
    direct = _mapping(lanes.get("direct_audio"))
    if direct:
        return str(_mapping(direct.get("claim_gate")).get("claim_ceiling", "unsupported"))
    return _best_claim(())


def _score(value: JsonValue | None) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value) / 100.0 if value > 1 else float(value)
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return None
        return parsed / 100.0 if parsed > 1 else parsed
    return None


def _has_both_classes(rows: Sequence[AudioScoreRow]) -> bool:
    return any(row.spoof for row in rows) and any(not row.spoof for row in rows)


def _rate(value: JsonValue | None) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 1.0


def _mapping(value: JsonValue | None) -> JsonMap:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: JsonValue | None) -> Sequence[JsonValue]:
    return value if isinstance(value, Sequence) and not isinstance(value, str) else ()


def _text(value: JsonValue | None, default: str) -> str:
    text = str(value or "").strip()
    return text if text else default
