from __future__ import annotations

from deepfake_lens.json_types import float_value, int_value, object_list, object_rows, object_value


def sub_score(payload: dict[str, object], key: str) -> float:
    sub_scores = object_value(payload.get("sub_scores"))
    score = object_value(sub_scores.get(key))
    return float_value(score.get("score"))


def claim_level(payload: dict[str, object]) -> str:
    claim_strength = object_value(payload.get("claim_strength"))
    return str(claim_strength.get("level") or payload.get("claim_level") or "")


def lane_rows(
    modality_readiness: dict[str, object],
    image_benchmark: dict[str, object],
    video_benchmark: dict[str, object],
    audio_benchmark: dict[str, object],
    source_eval: dict[str, object],
    provenance: dict[str, object],
) -> list[dict[str, object]]:
    return [
        _lane("image", modality_readiness, _samples_from_rows(image_benchmark)),
        _lane("video", modality_readiness, _samples_from_video(video_benchmark)),
        _lane("audio", modality_readiness, _samples_from_audio(audio_benchmark)),
        _lane("source", modality_readiness, int_value(source_eval.get("known_source_samples")) or int_value(source_eval.get("samples"))),
        _provenance_lane(modality_readiness, provenance),
    ]


def unsupported_rows(
    unsupported_lanes: list[dict[str, object]],
    release_gate_blockers: list[dict[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = [
        {
            "lane": str(row.get("lane", "")),
            "status": str(row.get("status", "")),
            "reason": str(row.get("reason", "")),
        }
        for row in unsupported_lanes
    ]
    rows.extend(
        {
            "id": str(blocker.get("id", "")),
            "severity": str(blocker.get("severity", "")),
            "blocker": str(blocker.get("blocker", "")),
            "reason": str(blocker.get("blocker", "")),
        }
        for blocker in release_gate_blockers
    )
    return rows


def metric_delta_summary(metric_delta: dict[str, object]) -> dict[str, object]:
    return {
        "status": str(metric_delta.get("status", "missing")),
        "improvement_kinds": object_list(metric_delta.get("improvement_kinds")),
        "blocker_codes": object_list(metric_delta.get("blocker_codes")),
    }


def fresh_benchmark_gate(evaluation_farm: dict[str, object]) -> dict[str, object]:
    policy = object_value(evaluation_farm.get("readiness_input_policy"))
    cache = object_value(evaluation_farm.get("cache_manifest"))
    evaluation_only_training_allowed = bool(policy.get("evaluation_only_training_allowed"))
    for pack in object_rows(cache.get("packs")):
        if str(pack.get("role", "")) == "evaluation-only" and bool(pack.get("train_allowed")):
            evaluation_only_training_allowed = True
    coverage = object_value(evaluation_farm.get("coverage"))
    coverage_failures = [name for name, row in coverage.items() if str(object_value(row).get("status", "")) != "pass"]
    status = "pass" if (
        str(evaluation_farm.get("status", "")) == "pass"
        and str(evaluation_farm.get("freshness_gate", "")) == "fresh"
        and bool(policy.get("fresh_only"))
        and not evaluation_only_training_allowed
        and not coverage_failures
    ) else "fail"
    return {
        "status": status,
        "farm_status": str(evaluation_farm.get("status", "missing")),
        "freshness_gate": str(evaluation_farm.get("freshness_gate", "missing")),
        "fresh_only": bool(policy.get("fresh_only")),
        "evaluation_only_training_allowed": evaluation_only_training_allowed,
        "coverage_failures": sorted(coverage_failures),
    }


def evidence_integrity(evidence_manifest: dict[str, object], metric_delta: dict[str, object]) -> dict[str, object]:
    manifest_status = str(evidence_manifest.get("status", "missing"))
    metric_delta_status = str(metric_delta.get("status", "missing"))
    status = "pass" if manifest_status == "pass" and metric_delta_status in {"pass", "passed", "improved"} else "fail"
    return {
        "status": status,
        "manifest_status": manifest_status,
        "metric_delta_status": metric_delta_status,
        "manifest_summary": object_value(evidence_manifest.get("summary")),
    }


def final_reviewer(
    *,
    score_target_supported: bool,
    quality_passed: bool,
    web_smoke_passed: bool,
    fresh_benchmark_gate: dict[str, object],
    evidence_integrity: dict[str, object],
) -> dict[str, object]:
    evidence_approved = (
        quality_passed
        and web_smoke_passed
        and str(fresh_benchmark_gate.get("status", "")) == "pass"
        and str(evidence_integrity.get("status", "")) == "pass"
    )
    return {
        "evidence_approved": evidence_approved,
        "claim_language_approved": True,
        "strong_readiness_approved": score_target_supported and evidence_approved,
        "decision": "approve_bounded_local_triage_claims" if evidence_approved else "blocked_until_evidence_gates_pass",
        "notes": [
            "Bounded claim language may be approved even when strong readiness is not.",
            "Strong readiness remains false unless the score target and all evidence gates pass.",
        ],
    }


def claimable_text(final_readiness: dict[str, object], score_target_supported: bool) -> str:
    decision = str(final_readiness.get("decision", "blocked"))
    if score_target_supported:
        return "Evidence supports a strong operational triage claim under the configured gates."
    return f"Evidence supports bounded local triage only; final decision is {decision}."


def cannot_claim_text(score_target_supported: bool) -> list[str]:
    items = [
        "Legal certainty or proof of manipulation.",
        "Exact generator identity for arbitrary metadata-stripped media.",
        "Human-authentic conclusion from missing provenance or watermark evidence.",
    ]
    if not score_target_supported:
        items.append("A 9.5 readiness score is not evidence-supported by the current held-out gates.")
    return items


def _lane(name: str, readiness: dict[str, object], samples: int) -> dict[str, object]:
    row = object_value(readiness.get(name))
    return {
        "lane": name,
        "status": str(row.get("status", "unsupported")),
        "evidence": str(row.get("evidence", "")),
        "samples": samples,
    }


def _provenance_lane(readiness: dict[str, object], provenance: dict[str, object]) -> dict[str, object]:
    summary = object_value(provenance.get("summary"))
    samples = len(object_rows(provenance.get("items"))) or int_value(summary.get("files"))
    verified = int_value(summary.get("official_verifier_verified")) or int_value(summary.get("verified"))
    if verified:
        return {
            "lane": "provenance",
            "status": "verified-fixture",
            "evidence": f"{verified} local verifier fixture(s) verified; absence still proves nothing for other files",
            "samples": samples,
        }
    return _lane("provenance", readiness, samples)


def _samples_from_rows(payload: dict[str, object]) -> int:
    rows = object_rows(payload.get("rows"))
    return max((int_value(row.get("samples")) for row in rows), default=0)


def _samples_from_video(payload: dict[str, object]) -> int:
    return int_value(payload.get("frame_count")) or _samples_from_rows(payload)


def _samples_from_audio(payload: dict[str, object]) -> int:
    sample_counts = object_value(payload.get("sample_counts"))
    summary = object_value(payload.get("summary"))
    summary_sample_counts = object_value(summary.get("sample_counts"))
    metric_output = object_value(summary.get("metric_output"))
    claim_gate = object_value(metric_output.get("claim_gate"))
    current_counts = object_value(claim_gate.get("current_counts"))
    return (
        int_value(sample_counts.get("total"))
        or int_value(summary_sample_counts.get("total"))
        or int_value(summary.get("count"))
        or int_value(current_counts.get("total"))
        or _samples_from_rows(payload)
    )
