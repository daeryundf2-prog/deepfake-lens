from __future__ import annotations

from .audio_readiness import audio_gate_evidence
from .json_types import float_value, int_value, object_list, object_rows, object_value
from .readiness_claim_governance import public_dataset_gate_failed, required_public_dataset_gate
from .readiness_scorecard import row_passes_l4, row_passes_l4_5

def build_modality_readiness(
    benchmark: dict[str, object],
    source_eval: dict[str, object],
    audio: dict[str, object],
    video: dict[str, object],
    release: dict[str, object],
    release_gate_blockers: list[dict[str, object]],
) -> dict[str, dict[str, object]]:
    gate_blocked = _has_high_blocker(release_gate_blockers)
    return {
        "image": _image_readiness(benchmark, gate_blocked),
        "video": _video_readiness(video),
        "audio": _audio_readiness(audio),
        "source": _source_readiness(source_eval),
        "provenance": _provenance_readiness(release),
    }


def detector_performance_score(
    fallback: dict[str, object],
    modality_readiness: dict[str, dict[str, object]],
    release_gate_blockers: list[dict[str, object]],
) -> dict[str, object]:
    if _has_high_blocker(release_gate_blockers):
        return _score(6.8, "blocked-by-release-gate", "release gate blockers prevent detector readiness increase")
    strong_statuses = [
        str(_dict_value(modality_readiness.get(name)).get("status", ""))
        for name in ("image", "video", "audio")
    ]
    l4_count = strong_statuses.count("L4")
    l3_or_better_count = sum(1 for status in strong_statuses if status in {"L3", "L4"})
    if l4_count >= 2:
        return _score(9.5, "L4-gated", f"L4 modality lanes={l4_count}")
    if l4_count == 1:
        return _score(9.0, "L4-single-lane", "one L4 detector lane; independent lanes still required")
    if l3_or_better_count:
        return _score(8.5, "L3-gated", f"L3-or-better modality lanes={l3_or_better_count}")
    return fallback


def _image_readiness(benchmark: dict[str, object], gate_blocked: bool) -> dict[str, object]:
    rows = _benchmark_rows(benchmark)
    if not rows:
        return _lane("blocked", "benchmark evidence is missing", 0)
    best = _with_image_counts(max(rows, key=_row_samples), benchmark)
    samples = _row_samples(best)
    public_gate = required_public_dataset_gate(benchmark)
    metric_confidence_blockers = _metric_confidence_blockers(best)
    if gate_blocked:
        return _lane("blocked", "release gate blocker prevents detector readiness increase", samples)
    if row_passes_l4_5(best, _independent_review_passed(benchmark)):
        return _lane("L4.5", "held-out image metric gate passed with high-confidence evidence", samples)
    l4_candidate = {**best, "expected_calibration_error": 0.0} if "expected_calibration_error" not in best else best
    if row_passes_l4(l4_candidate, _independent_review_passed(benchmark)):
        return _lane("L4", "held-out image metric gate passed with independent review", samples)
    if _row_passes_l3(best):
        evidence = "held-out image metric gate passed"
        if public_dataset_gate_failed(public_gate):
            evidence = f"{evidence}; required public dataset gate still blocks stronger/global wording"
        return _lane("L3", evidence, samples)
    if metric_confidence_blockers:
        return _lane(
            "sample-ready",
            "image benchmark exists but metric confidence gates are below L3",
            samples,
            blockers=metric_confidence_blockers,
        )
    if public_dataset_gate_failed(public_gate):
        return _lane("sample-ready", "required public dataset recall/FPR gate failed", samples)
    return _lane("sample-ready", "image benchmark exists but metric/sample gates are below L3", samples)


def _video_readiness(video: dict[str, object]) -> dict[str, object]:
    frames = _video_frame_count(video)
    if frames == 0:
        return _lane("unsupported", "video benchmark evidence is missing", 0)
    if _media_passes_l4(video):
        return _lane("L4", "held-out video metric gate passed", frames)
    if _media_passes_l3(video):
        return _lane("L3", "held-out video metric gate passed", frames)
    return _lane("sample-only", "video evidence exists but metric/sample gates are below L3", frames)


def _audio_readiness(audio: dict[str, object]) -> dict[str, object]:
    evidence = audio_gate_evidence(audio)
    samples = evidence.total_samples
    if samples == 0:
        return _lane("unsupported", "audio benchmark evidence is missing", 0)
    if evidence.passes_l4():
        return _lane("L4", "held-out audio metric gate passed", samples)
    if evidence.passes_l3():
        return _lane("L3", "held-out audio metric gate passed", samples)
    blockers = ", ".join(evidence.l3_blockers())
    return _lane("sample-only", f"audio evidence exists but metric/sample gates are below L3: {blockers}", samples)


def _source_readiness(source_eval: dict[str, object]) -> dict[str, object]:
    blockers = _source_eval_blockers(source_eval)
    if blockers:
        return {"status": "blocked", "evidence": "; ".join(blockers), "samples": _int_value(source_eval.get("samples"))}
    return {"status": "ready", "evidence": "open-set source gate and claim policy passed", "samples": _int_value(source_eval.get("samples"))}


def _provenance_readiness(release: dict[str, object]) -> dict[str, object]:
    verifiers = _verifier_records(release)
    if not verifiers:
        return {"status": "unavailable", "evidence": "no provenance verifier artifact", "samples": 0}
    if any(_verifier_verified(item) for item in verifiers):
        return {"status": "verified", "evidence": "at least one provenance verifier artifact is valid", "samples": len(verifiers)}
    if any(str(item.get("status", "")) in {"present", "trusted"} for item in verifiers):
        return {"status": "present", "evidence": "provenance artifact present but not verified", "samples": len(verifiers)}
    return {"status": "unavailable", "evidence": "provenance verifier unavailable or unsupported", "samples": len(verifiers)}


def _row_passes_l3(row: dict[str, object]) -> bool:
    return (
        _positive_count(row) >= 100
        and _negative_count(row) >= 100
        and _float_value(row.get("false_positive_rate")) <= 0.10
        and _float_value(row.get("auroc")) >= 0.75
        and _float_value(row.get("average_precision")) >= 0.75
        and not _metric_confidence_blockers(row)
    )


def _media_passes_l3(payload: dict[str, object]) -> bool:
    metrics = _dict_value(payload.get("metrics"))
    return (
        _media_positive_count(payload) >= 100
        and _media_negative_count(payload) >= 100
        and _float_value(metrics.get("false_positive_rate")) <= 0.10
        and _float_value(metrics.get("auroc")) >= 0.75
        and _float_value(metrics.get("average_precision")) >= 0.75
    )


def _media_passes_l4(payload: dict[str, object]) -> bool:
    metrics = _dict_value(payload.get("metrics"))
    return (
        _media_positive_count(payload) >= 500
        and _media_negative_count(payload) >= 500
        and _float_value(metrics.get("false_positive_rate")) <= 0.05
        and _float_value(metrics.get("recall")) >= 0.5
        and _float_value(metrics.get("auroc")) >= 0.85
        and _float_value(metrics.get("average_precision")) >= 0.85
    )


def _source_eval_blockers(source_eval: dict[str, object]) -> list[str]:
    blockers = _strings(source_eval.get("ready_blockers"))
    if not bool(source_eval.get("ready")) and not blockers:
        blockers.append("source attribution is not ready")
    evaluation_scope = _dict_value(source_eval.get("evaluation_scope"))
    if bool(evaluation_scope.get("resubstitution")):
        blockers.append("source attribution eval is resubstitution/same-data")
    if bool(source_eval.get("ready")) and not bool(_dict_value(source_eval.get("open_set_gate")).get("passed")):
        blockers.append("source attribution open-set gate did not pass")
    if bool(source_eval.get("ready")) and not bool(_dict_value(source_eval.get("source_claim_policy")).get("allowed")):
        blockers.append("source attribution claim policy is not allowed")
    return _dedupe_strings(blockers)


def _verifier_records(payload: dict[str, object]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for key in ("provenance_verifiers", "provenance_verifier_evidence", "watermark_verifiers"):
        value = payload.get(key)
        records.extend(object_rows(value))
        single = object_value(value)
        if single:
            records.append(single)
    return records


def _verifier_verified(item: dict[str, object]) -> bool:
    return str(item.get("status", "")) in {"verified", "valid"} or bool(item.get("valid"))


def _independent_review_passed(benchmark: dict[str, object]) -> bool:
    return bool(_dict_value(benchmark.get("independent_review")).get("passed"))


def _lane(status: str, evidence: str, samples: int, *, blockers: list[str] | None = None) -> dict[str, object]:
    payload: dict[str, object] = {"status": status, "evidence": evidence, "samples": samples}
    if blockers:
        payload["blockers"] = blockers
    return payload


def _score(value: float, status: str, evidence: str) -> dict[str, object]:
    return {"score": round(max(0.0, min(10.0, value)), 1), "status": status, "evidence": evidence}


def _has_high_blocker(blockers: list[dict[str, object]]) -> bool:
    return any(str(blocker.get("severity", "")) == "high" for blocker in blockers)


def _benchmark_rows(payload: dict[str, object]) -> list[dict[str, object]]:
    return object_rows(payload.get("rows"))


def _row_samples(row: dict[str, object]) -> int:
    return max(_int_value(row.get("samples")), _positive_count(row) + _negative_count(row))


def _positive_count(row: dict[str, object]) -> int:
    return _int_value(row.get("positive_samples")) or _int_value(row.get("ai_samples")) or _int_value(row.get("spoof_samples"))


def _negative_count(row: dict[str, object]) -> int:
    return _int_value(row.get("negative_samples")) or _int_value(row.get("real_samples")) or _int_value(row.get("bona_fide_samples"))


def _with_image_counts(row: dict[str, object], benchmark: dict[str, object]) -> dict[str, object]:
    if _positive_count(row) and _negative_count(row):
        return row
    image_counts = _dict_value(_dict_value(_dict_value(benchmark.get("sample_counts")).get("by_media_type")).get("image"))
    if not image_counts:
        return row
    enriched = dict(row)
    enriched["positive_samples"] = _int_value(image_counts.get("positive"))
    enriched["negative_samples"] = _int_value(image_counts.get("negative"))
    return enriched


def _recall(row: dict[str, object]) -> float:
    recall = _float_value(row.get("recall"))
    if recall:
        return recall
    false_negative_rate = _float_value(row.get("false_negative_rate"))
    return max(0.0, 1.0 - false_negative_rate) if false_negative_rate else 0.0


def _metric_confidence_blockers(row: dict[str, object]) -> list[str]:
    blockers: list[str] = []
    if _float_value(row.get("false_negative_rate")) > 0.20:
        blockers.append("false_negative_rate_above_0.20")
    if _float_value(row.get("expected_calibration_error")) > 0.05:
        blockers.append("expected_calibration_error_above_0.05")
    recall_lower = _recall_lower_confidence_bound(row)
    if recall_lower and recall_lower < 0.80:
        blockers.append("recall_lower_confidence_bound_below_0.80")
    return blockers


def _recall_lower_confidence_bound(row: dict[str, object]) -> float:
    confidence_intervals = _dict_value(row.get("confidence_intervals"))
    recall = _dict_value(confidence_intervals.get("recall"))
    return _float_value(row.get("recall_lower_confidence_bound") or recall.get("lower"))


def _media_positive_count(payload: dict[str, object]) -> int:
    return _int_value(payload.get("positive_samples")) or _int_value(payload.get("spoof_samples")) or _label_count(payload, "positive")


def _media_negative_count(payload: dict[str, object]) -> int:
    return _int_value(payload.get("negative_samples")) or _int_value(payload.get("bona_fide_samples")) or _label_count(payload, "negative")


def _label_count(payload: dict[str, object], label: str) -> int:
    counts = _dict_value(payload.get("sample_counts"))
    by_label = _dict_value(counts.get("by_label"))
    return _int_value(by_label.get(label))


def _video_frame_count(payload: dict[str, object]) -> int:
    frame_count = _int_value(payload.get("frame_count"))
    if frame_count:
        return frame_count
    return _media_positive_count(payload) + _media_negative_count(payload)


def _dict_value(value: object) -> dict[str, object]:
    return object_value(value)


def _strings(value: object) -> list[str]:
    return [str(item) for item in object_list(value)]


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _int_value(value: object) -> int:
    return int_value(value)


def _float_value(value: object) -> float:
    return float_value(value)
