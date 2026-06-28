from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from .audio_readiness import audio_sample_count
from .json_types import float_value, int_value, object_list, object_rows, object_value
from .readiness_claim_governance import (
    build_claim_strength_governance,
    public_dataset_gate_failed,
    required_public_dataset_gate,
)
from .readiness_gates import build_modality_readiness
from .readiness_multimodal import multimodal_ready
from .readiness_release_gates import build_release_gate_blockers
from .readiness_scorecard import build_detector_performance_scorecard, detector_performance_from_scorecard


READINESS_VERSION = "deepfake-lens-commercial-readiness-v1"
PILOT_SCORE_MINIMA = {
    "detector_performance": 8.5,
    "claim_honesty": 9.5,
    "security_privacy": 9.5,
    "code_quality": 9.0,
}
_JSON_LOADS: Callable[[str], object] = json.loads


def build_readiness_report(
    root: Path | str,
    *,
    release_path: Path | str | None = None,
    scan_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
    claim_policy_path: Path | str | None = None,
    security_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    audio_path: Path | str | None = None,
    video_path: Path | str | None = None,
    web_smoke_path: Path | str | None = None,
    quality_path: Path | str | None = None,
    metric_delta_path: Path | str | None = None,
) -> dict[str, object]:
    root_path = Path(root)
    release, release_error = _read_evidence_json(root_path, release_path, "artifacts/release-check.json", "release")
    scan, scan_error = _read_evidence_json(root_path, scan_path, "artifacts/scan.json", "scan")
    benchmark, benchmark_error = _read_evidence_json(root_path, benchmark_path, "artifacts/benchmark.json", "benchmark")
    claim, claim_error = _read_evidence_json(root_path, claim_policy_path, "artifacts/claim-policy.json", "claim_policy")
    security, security_error = _read_evidence_json(root_path, security_path, "artifacts/security-check.json", "security")
    source_eval, source_eval_error = _read_evidence_json(root_path, source_eval_path, "artifacts/source-attribution-eval.json", "source_eval")
    audio, audio_error = _read_optional_evidence_json(audio_path, "audio")
    video, video_error = _read_optional_evidence_json(video_path, "video")
    web_smoke, web_smoke_error = _read_optional_evidence_json(web_smoke_path, "web_smoke")
    quality, quality_error = _read_optional_evidence_json(quality_path, "quality")
    metric_delta, metric_delta_error = _read_optional_evidence_json(metric_delta_path, "metric_delta")
    evidence_errors = [
        error
        for error in [
            release_error,
            scan_error,
            benchmark_error,
            claim_error,
            security_error,
            source_eval_error,
            audio_error,
            video_error,
            web_smoke_error,
            quality_error,
            metric_delta_error,
        ]
        if error is not None
    ]

    release_gate_blockers = build_release_gate_blockers(benchmark, release, claim, metric_delta)
    public_dataset_gate = required_public_dataset_gate(benchmark)
    blockers = _blockers(release, benchmark, claim, security, source_eval, audio, video, evidence_errors)
    blockers.extend(release_gate_blockers)
    blockers.extend(_required_public_dataset_blockers(public_dataset_gate))
    working_lanes, unsupported_lanes = _lanes(benchmark, source_eval, audio, video, scan)
    modality_readiness = build_modality_readiness(benchmark, source_eval, audio, video, release, release_gate_blockers)
    sub_scores = _sub_scores(release, benchmark, claim, security, scan, web_smoke, quality, blockers)
    detector_performance_scorecard = build_detector_performance_scorecard(
        benchmark,
        audio,
        video,
        modality_readiness,
        release_gate_blockers,
        public_dataset_gate,
    )
    sub_scores["detector_performance"] = detector_performance_from_scorecard(detector_performance_scorecard)
    _apply_required_public_dataset_score_gate(sub_scores, public_dataset_gate)
    blockers.extend(_score_gate_blockers(sub_scores))
    overall = round(sum(_score_value(item) for item in sub_scores.values()) / max(1, len(sub_scores)), 1)
    multimodal_ready_value = multimodal_ready(modality_readiness, unsupported_lanes)
    outcomes = _readiness_outcomes(release, blockers, overall, multimodal_ready_value, sub_scores)
    decision = _decision(outcomes)
    claim_strength_governance = build_claim_strength_governance(modality_readiness, public_dataset_gate)
    score_target_supported = _score_target_supported(
        decision,
        overall,
        release_gate_blockers,
        claim_strength_governance,
    )
    return {
        "version": READINESS_VERSION,
        "decision": decision,
        "score_target_supported": score_target_supported,
        "overall_status": _overall_status(outcomes),
        "outcomes": outcomes,
        "overall_score": overall,
        "multimodal_ready": multimodal_ready_value,
        "sub_scores": sub_scores,
        "working_lanes": working_lanes,
        "unsupported_lanes": unsupported_lanes,
        "modality_readiness": modality_readiness,
        "detector_performance_scorecard": detector_performance_scorecard,
        "claim_strength_governance": claim_strength_governance,
        "release_gate_blockers": release_gate_blockers,
        "blockers": blockers,
        "blockers_by_severity": _blockers_by_severity(blockers),
        "evidence_path_errors": evidence_errors,
        "false_positive_notes": _metric_notes(benchmark, "false_positive_rate"),
        "false_negative_notes": _metric_notes(benchmark, "false_negative_rate"),
        "release_status": release.get("status", "missing"),
        "release_ready": bool(release.get("ready")),
        "sample_ready": bool(release.get("sample_ready")),
        "claim_level": _claim_level(claim),
        "evidence_paths": {
            "release": str(_default_path(root_path, release_path, "artifacts/release-check.json")),
            "scan": str(_default_path(root_path, scan_path, "artifacts/scan.json")),
            "benchmark": str(_default_path(root_path, benchmark_path, "artifacts/benchmark.json")),
            "claim_policy": str(_default_path(root_path, claim_policy_path, "artifacts/claim-policy.json")),
            "security": str(_default_path(root_path, security_path, "artifacts/security-check.json")),
            "source_eval": str(_default_path(root_path, source_eval_path, "artifacts/source-attribution-eval.json")),
            "audio": str(audio_path or ""),
            "video": str(video_path or ""),
            "web_smoke": str(web_smoke_path or ""),
            "quality": str(quality_path or ""),
            "metric_delta": str(metric_delta_path or ""),
        },
        "notes": [
            "Scores are commercial-readiness triage, not detector accuracy.",
            "Unsupported/sample-only lanes reduce the overall decision even when release evidence is internally consistent.",
            "Do not claim 9.5+ overall until larger held-out public datasets and independent review confirm image, video, and audio performance.",
        ],
    }


def write_readiness_report(
    output_path: Path | str,
    root: Path | str,
    *,
    release_path: Path | str | None = None,
    scan_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
    claim_policy_path: Path | str | None = None,
    security_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    audio_path: Path | str | None = None,
    video_path: Path | str | None = None,
    web_smoke_path: Path | str | None = None,
    quality_path: Path | str | None = None,
    metric_delta_path: Path | str | None = None,
) -> dict[str, object]:
    payload = build_readiness_report(
        root,
        release_path=release_path,
        scan_path=scan_path,
        benchmark_path=benchmark_path,
        claim_policy_path=claim_policy_path,
        security_path=security_path,
        source_eval_path=source_eval_path,
        audio_path=audio_path,
        video_path=video_path,
        web_smoke_path=web_smoke_path,
        quality_path=quality_path,
        metric_delta_path=metric_delta_path,
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_readiness_markdown(output_path: Path | str, payload: dict[str, object]) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Deepfake Lens Commercial Readiness",
        "",
        f"Decision: {payload.get('decision', 'blocked')}",
        f"Overall score: {payload.get('overall_score', 0)} / 10",
        f"Multimodal ready: {payload.get('multimodal_ready', False)}",
        "",
        "## Sub-scores",
    ]
    for key, value in _dict_value(payload.get("sub_scores")).items():
        row = _dict_value(value)
        lines.append(f"- {key}: {row.get('score', 0)} / 10 - {row.get('status', '')}")
    lines.extend(["", "## Blockers"])
    for blocker in _list_value(payload.get("blockers")):
        row = _dict_value(blocker)
        lines.append(f"- [{row.get('severity', 'low')}] {row.get('area', '')}: {row.get('blocker', '')} | fix: {row.get('remediation', '')}")
    lines.extend(["", "## Limited Working Lanes"])
    for lane in _list_value(payload.get("working_lanes")):
        row = _dict_value(lane)
        status = str(row.get("status", ""))
        if "limited" in status or "sample" in status:
            lines.append(f"- {row.get('lane', '')}: {status} - {row.get('evidence', '')}")
    lines.extend(["", "## Unsupported Or Sample-Only Lanes"])
    for lane in _list_value(payload.get("unsupported_lanes")):
        row = _dict_value(lane)
        lines.append(f"- {row.get('lane', '')}: {row.get('status', '')} - {row.get('reason', '')}")
    lines.extend(["", "## Modality Readiness"])
    for name, value in _dict_value(payload.get("modality_readiness")).items():
        row = _dict_value(value)
        lines.append(f"- {name}: {row.get('status', '')} - {row.get('evidence', '')}")
    scorecard = _dict_value(payload.get("detector_performance_scorecard"))
    actual = _dict_value(scorecard.get("actual_detector_performance"))
    repeatability = _dict_value(scorecard.get("pipeline_repeatability"))
    lines.extend(["", "## Detector Performance Scorecard"])
    lines.append(f"- Actual detector performance: {actual.get('score', 0)} / 10 - {actual.get('status', '')}")
    lines.append(f"- Pipeline repeatability: {repeatability.get('score', 0)} / 10 - {repeatability.get('status', '')}")
    for item in _list_value(scorecard.get("blocked_gates")):
        lines.append(f"- Blocked gate: {item}")
    governance = _dict_value(payload.get("claim_strength_governance"))
    contract = _dict_value(governance.get("commercial_grade_contract"))
    public_gate = _dict_value(governance.get("required_public_dataset_gate"))
    lines.extend(["", "## Claim Strength Governance"])
    lines.append(f"- Max claim scope: {contract.get('max_claim_scope', 'sample_only')}")
    lines.append(f"- Global commercial-grade allowed: {contract.get('global_commercial_grade_allowed', False)}")
    lines.append(f"- Narrow L4 claim allowed: {contract.get('narrow_l4_claim_allowed', False)}")
    lines.append(f"- Required public dataset gate: {public_gate.get('status', 'not_applicable')}")
    for item in _list_value(governance.get("recommended_wording")):
        lines.append(f"- Recommended wording: {item}")
    lines.extend(["", "## Release Gate Blockers"])
    for blocker in _list_value(payload.get("release_gate_blockers")):
        row = _dict_value(blocker)
        lines.append(f"- {row.get('id', '')}: {row.get('blocker', '')}")
    _ = output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _sub_scores(
    release: dict[str, object],
    benchmark: dict[str, object],
    claim: dict[str, object],
    security: dict[str, object],
    scan: dict[str, object],
    web_smoke: dict[str, object],
    quality: dict[str, object],
    blockers: list[dict[str, object]],
) -> dict[str, dict[str, object]]:
    rows = _benchmark_rows(benchmark)
    best_samples = max((_int_value(row.get("samples")) for row in rows), default=0)
    quality_statuses = {str(_dict_value(row.get("quality_gate")).get("status", "")) for row in rows}
    detector_score = 8.5 if "claimable" in quality_statuses else 6.4 if rows else 3.0
    if best_samples < 100:
        detector_score = min(detector_score, 6.8)
    claim_level = _claim_level(claim)
    return {
        "detector_performance": _score(detector_score, "sample-limited" if detector_score < 8.5 else "claimable", f"benchmark rows={len(rows)}, max samples={best_samples}"),
        "claim_honesty": _score(9.6 if claim_level in {"L0", "L1", "L2", "source_hint"} else 8.0, "bounded", f"claim level={claim_level}"),
        "reproducibility": _score(8.8 if bool(release.get("ready_for_evidence_release")) else 5.0, "evidence-gated", f"release status={release.get('status', 'missing')}"),
        "product_ux": _score(8.0 if _scan_total(scan) > 0 else 4.0, "local-cli-web" if web_smoke or _scan_total(scan) > 0 else "missing-smoke", f"scan total={_scan_total(scan)}"),
        "security_privacy": _score(9.5 if bool(security.get("passed")) and not _list_value(security.get("findings")) else 5.0, "local-first" if bool(security.get("passed")) else "blocked", "security-check"),
        "code_quality": _code_quality_score(quality, blockers),
        "docs": _score(9.5 if bool(release.get("ready_for_docs")) else 5.0, "complete" if bool(release.get("ready_for_docs")) else "missing", "operator/model/benchmark/claim/privacy/support docs"),
    }


def _blockers(
    release: dict[str, object],
    benchmark: dict[str, object],
    claim: dict[str, object],
    security: dict[str, object],
    source_eval: dict[str, object],
    audio: dict[str, object],
    video: dict[str, object],
    evidence_errors: list[dict[str, object]],
) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for error in evidence_errors:
        blockers.append(_blocker("high", "evidence", str(error.get("error", "evidence path error")), f"Fix or remove explicit {error.get('label', 'evidence')} evidence path: {error.get('path', '')}"))
    for item in _list_value(release.get("release_blockers")):
        blockers.append(_blocker("high", "release", str(item), "Fix the release gate blocker before pilot use."))
    if not bool(security.get("passed")):
        blockers.append(_blocker("high", "security/privacy", "security-check did not pass", "Run and fix deepfake_lens security output."))
    for item in _list_value(release.get("full_release_limitations")):
        blockers.append(_blocker("medium", "full release", str(item), "Provide claimable external benchmark/source evidence or keep sample-only wording."))
    if not _benchmark_rows(benchmark):
        blockers.append(_blocker("high", "detector performance", "benchmark evidence is missing", "Generate benchmark.json and holdout calibration evidence."))
    if not audio:
        blockers.append(_blocker("medium", "audio", "audio benchmark evidence is missing", "Run audio analysis/eval against held-out audio data or mark audio unsupported."))
    elif audio_sample_count(audio) < 100:
        blockers.append(_blocker("low", "audio", "audio evidence is sample-only and below 100 samples", "Run held-out ASVspoof/MLAAD/WaveFake-style audio benchmarks before stronger audio claims."))
    if not video:
        blockers.append(_blocker("medium", "video", "video benchmark evidence is missing", "Run bounded video frame/temporal benchmark or mark video limited."))
    elif _video_frame_count(video) < 100:
        blockers.append(_blocker("low", "video", "video evidence is sample-only and below 100 frames", "Run held-out video/frame benchmarks before stronger video claims."))
    source_blockers = _source_eval_blockers(source_eval)
    if source_blockers:
        blockers.append(_blocker("medium", "source attribution", "; ".join(source_blockers), "Add held-out source/open-set evidence with allowed source-claim policy or keep generator naming disabled."))
    if not _claim_level(claim):
        blockers.append(_blocker("medium", "claim policy", "claim-policy artifact is missing", "Generate claim-policy JSON before external reporting."))
    return blockers


def _lanes(
    benchmark: dict[str, object],
    source_eval: dict[str, object],
    audio: dict[str, object],
    video: dict[str, object],
    scan: dict[str, object],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    working: list[dict[str, object]] = []
    unsupported: list[dict[str, object]] = []
    rows = _benchmark_rows(benchmark)
    if rows:
        working.append({"lane": "image screening", "status": "sample-ready", "evidence": "benchmark rows present", "samples": max(_int_value(row.get("samples")) for row in rows)})
    else:
        unsupported.append({"lane": "image screening", "status": "blocked", "reason": "benchmark evidence is missing"})
    if audio:
        working.append({"lane": "audio triage", "status": "limited/sample-only", "evidence": "audio report present", "samples": audio_sample_count(audio)})
    else:
        unsupported.append({"lane": "audio triage", "status": "unsupported/sample-only", "reason": "audio benchmark evidence is missing"})
    if video:
        working.append({"lane": "video frame triage", "status": "limited/sample-only", "evidence": "video report present", "frames": _video_frame_count(video)})
    else:
        unsupported.append({"lane": "video frame triage", "status": "unsupported/sample-only", "reason": "video benchmark evidence is missing"})
    source_blockers = _source_eval_blockers(source_eval)
    if not source_blockers:
        working.append({"lane": "source attribution", "status": "limited", "evidence": "source-eval ready"})
    else:
        unsupported.append({"lane": "source attribution", "status": "unsupported/sample-only", "reason": "; ".join(source_blockers)})
    if _scan_total(scan) > 0:
        working.append({"lane": "folder triage", "status": "sample-ready", "evidence": "scan JSON present", "items": _scan_total(scan)})
    return working, unsupported


def _readiness_outcomes(
    release: dict[str, object],
    blockers: list[dict[str, object]],
    overall: float,
    multimodal_ready: bool,
    sub_scores: dict[str, dict[str, object]],
) -> dict[str, dict[str, object]]:
    blocked = _has_high_blocker(blockers) or str(release.get("status", "blocked")) == "blocked"
    blocker_reasons = _blocker_reasons(blockers)
    sample_allowed = not blocked and (bool(release.get("sample_ready")) or bool(release.get("ready")) or overall > 0)
    sample_reasons = [] if sample_allowed else blocker_reasons or ["no sample-ready release evidence"]
    limited_reasons = _limited_pilot_reasons(release, blocker_reasons, overall, multimodal_ready, sub_scores)
    ready_reasons = list(limited_reasons)
    if not bool(release.get("ready")):
        ready_reasons.append("release ready=false")
    return {
        "sample_ready": _outcome(sample_allowed, sample_reasons),
        "limited_pilot": _outcome(sample_allowed and not limited_reasons, limited_reasons),
        "ready": _outcome(sample_allowed and not limited_reasons and bool(release.get("ready")), ready_reasons),
    }


def _limited_pilot_reasons(
    release: dict[str, object],
    blocker_reasons: list[str],
    overall: float,
    multimodal_ready: bool,
    sub_scores: dict[str, dict[str, object]],
) -> list[str]:
    reasons: list[str] = []
    if str(release.get("status", "")) not in {"ready", "sample_ready"}:
        reasons.append(f"release status={release.get('status', 'missing')}")
    if not multimodal_ready:
        reasons.extend(blocker_reasons or ["audio/video modality readiness is below L3"])
    if overall < 9.0:
        reasons.append(f"overall score {overall:g} is below limited_pilot minimum 9")
    for key, minimum in PILOT_SCORE_MINIMA.items():
        score = _score_value(sub_scores.get(key))
        if score < minimum:
            reasons.append(f"{key} score {score:g} is below pilot minimum {minimum:g}")
    return _dedupe_strings(reasons)


def _outcome(allowed: bool, reasons: list[str]) -> dict[str, object]:
    return {
        "allowed": allowed,
        "status": "allowed" if allowed else "blocked",
        "reasons": reasons,
    }


def _decision(outcomes: dict[str, dict[str, object]]) -> str:
    if bool(_dict_value(outcomes.get("ready")).get("allowed")):
        return "ready"
    if bool(_dict_value(outcomes.get("limited_pilot")).get("allowed")):
        return "limited_pilot"
    if bool(_dict_value(outcomes.get("sample_ready")).get("allowed")):
        return "sample_only"
    return "blocked"


def _overall_status(outcomes: dict[str, dict[str, object]]) -> str:
    if bool(_dict_value(outcomes.get("ready")).get("allowed")):
        return "ready"
    if bool(_dict_value(outcomes.get("limited_pilot")).get("allowed")):
        return "limited_pilot"
    if bool(_dict_value(outcomes.get("sample_ready")).get("allowed")):
        return "sample_ready"
    return "blocked"


def _score_target_supported(
    decision: str,
    overall: float,
    release_gate_blockers: list[dict[str, object]],
    claim_strength_governance: dict[str, object],
) -> bool:
    contract = _dict_value(claim_strength_governance.get("commercial_grade_contract"))
    return (
        overall >= 9.5
        and decision in {"limited_pilot", "ready"}
        and not release_gate_blockers
        and bool(contract.get("global_commercial_grade_allowed"))
    )


def _read_evidence_json(root: Path, path: Path | str | None, default: str, label: str) -> tuple[dict[str, object], dict[str, object] | None]:
    resolved = _default_path(root, path, default)
    return _read_json(resolved, label=label, explicit=path is not None)


def _read_optional_evidence_json(path: Path | str | None, label: str) -> tuple[dict[str, object], dict[str, object] | None]:
    if path is None:
        return {}, None
    return _read_json(Path(path), label=label, explicit=True)


def _read_json(path: Path, *, label: str, explicit: bool) -> tuple[dict[str, object], dict[str, object] | None]:
    try:
        payload = _JSON_LOADS(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return {}, _evidence_error(label, path, f"could not read {label} evidence path: {exc}") if explicit else None
    except json.JSONDecodeError as exc:
        return {}, _evidence_error(label, path, f"malformed {label} JSON: {exc.msg}")
    payload_object = object_value(payload)
    if not isinstance(payload, dict):
        return {}, _evidence_error(label, path, f"{label} JSON root must be an object")
    return payload_object, None


def _evidence_error(label: str, path: Path, error: str) -> dict[str, object]:
    return {"label": label, "path": str(path), "error": error}


def _source_eval_blockers(source_eval: dict[str, object]) -> list[str]:
    blockers = _strings(source_eval.get("ready_blockers"))
    ready = bool(source_eval.get("ready"))
    if not ready and not blockers:
        blockers.append("source attribution is not ready")
    evaluation_scope = _dict_value(source_eval.get("evaluation_scope"))
    if ready and not evaluation_scope:
        blockers.append("source attribution held-out evaluation scope is missing")
    if bool(evaluation_scope.get("resubstitution")):
        blockers.append("source attribution eval is resubstitution/same-data")
    open_set_gate = _dict_value(source_eval.get("open_set_gate"))
    if ready and not bool(open_set_gate.get("passed")):
        blockers.append("source attribution open-set gate did not pass")
    source_claim_policy = _dict_value(source_eval.get("source_claim_policy"))
    if ready and not bool(source_claim_policy.get("allowed")):
        blockers.append("source attribution claim policy is not allowed")
    return _dedupe_strings(blockers)


def _code_quality_score(quality: dict[str, object], blockers: list[dict[str, object]]) -> dict[str, object]:
    if not quality:
        return _score(7.5 if not _has_high_blocker(blockers) else 5.5, "missing-quality-evidence", "quality gate artifact is missing")
    if bool(quality.get("passed")):
        return _score(9.2, "full-pass", str(quality.get("evidence", "unit/ruff/compile/static checks passed")))
    if bool(quality.get("scoped_passed")):
        return _score(8.2, "scoped-pass-with-open-findings", str(quality.get("evidence", "targeted checks passed; project findings remain")))
    return _score(5.0, "blocked", str(quality.get("evidence", "quality gate did not pass")))


def _score_gate_blockers(sub_scores: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for key, minimum in PILOT_SCORE_MINIMA.items():
        score = _score_value(sub_scores.get(key))
        if score < minimum:
            blockers.append(_blocker("medium", "pilot score", f"{key} score {score:g} is below pilot minimum {minimum:g}", "Improve the evidence or keep the readiness decision sample-only."))
    return blockers


def _required_public_dataset_blockers(public_dataset_gate: dict[str, object]) -> list[dict[str, object]]:
    if not public_dataset_gate_failed(public_dataset_gate):
        return []
    blockers = "; ".join(str(item) for item in _list_value(public_dataset_gate.get("blockers")))
    return [
        _blocker(
            "medium",
            "detector performance",
            f"required public dataset gate failed: {blockers}",
            "Keep readiness sample-only until required public dataset rows pass recall/FPR gates.",
        )
    ]


def _apply_required_public_dataset_score_gate(
    sub_scores: dict[str, dict[str, object]],
    public_dataset_gate: dict[str, object],
) -> None:
    if not public_dataset_gate_failed(public_dataset_gate):
        return
    detector = _dict_value(sub_scores.get("detector_performance"))
    score = min(_score_value(detector), 6.8)
    sub_scores["detector_performance"] = _score(
        score,
        "required-public-dataset-gate-failed",
        "AIGC/Defactify/ForgeSpectrum/X-AIGD recall/FPR rows failed",
    )


def _blocker_reasons(blockers: list[dict[str, object]]) -> list[str]:
    return _dedupe_strings([str(blocker.get("blocker", "")) for blocker in blockers if blocker.get("blocker")])


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _default_path(root: Path, path: Path | str | None, default: str) -> Path:
    return Path(path) if path is not None else root / default


def _benchmark_rows(payload: dict[str, object]) -> list[dict[str, object]]:
    return object_rows(payload.get("rows"))


def _metric_notes(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    notes: list[dict[str, object]] = []
    for row in _benchmark_rows(payload):
        notes.append({"name": str(row.get("name", "")), "samples": _int_value(row.get("samples")), key: _float_value(row.get(key))})
    return notes


def _score(value: float, status: str, evidence: str) -> dict[str, object]:
    return {"score": round(max(0.0, min(10.0, value)), 1), "status": status, "evidence": evidence}


def _score_value(value: object) -> float:
    row = _dict_value(value)
    return _float_value(row.get("score"))


def _blocker(severity: str, area: str, blocker: str, remediation: str) -> dict[str, object]:
    return {"severity": severity, "area": area, "blocker": blocker, "remediation": remediation}


def _blockers_by_severity(blockers: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    grouped: dict[str, list[dict[str, object]]] = {"high": [], "medium": [], "low": []}
    for blocker in blockers:
        grouped.setdefault(str(blocker.get("severity", "low")), []).append(blocker)
    return grouped


def _has_high_blocker(blockers: list[dict[str, object]]) -> bool:
    return any(str(blocker.get("severity", "")) == "high" for blocker in blockers)


def _claim_level(payload: dict[str, object]) -> str:
    strength = _dict_value(payload.get("claim_strength"))
    return str(strength.get("level") or payload.get("claim_level") or "")


def _scan_total(payload: dict[str, object]) -> int:
    summary = _dict_value(payload.get("summary"))
    total = _int_value(summary.get("total"))
    if total:
        return total
    items = _list_value(payload.get("items"))
    if items:
        return len(items)
    file_evidence = _list_value(payload.get("file_evidence"))
    if file_evidence:
        return len(file_evidence)
    scan = _dict_value(payload.get("scan"))
    nested_summary = _dict_value(scan.get("summary"))
    nested_total = _int_value(nested_summary.get("total"))
    if nested_total:
        return nested_total
    nested_items = _list_value(scan.get("items"))
    return len(nested_items)


def _video_frame_count(payload: dict[str, object]) -> int:
    frame_count = _int_value(payload.get("frame_count"))
    if frame_count:
        return frame_count
    videos = _list_value(payload.get("videos"))
    if videos:
        return sum(_int_value(_dict_value(video).get("frame_count")) for video in videos)
    items = _list_value(payload.get("items"))
    return len(items)


def _list_value(value: object) -> list[object]:
    return object_list(value)


def _dict_value(value: object) -> dict[str, object]:
    return object_value(value)


def _strings(value: object) -> list[str]:
    return [str(item) for item in object_list(value)]


def _int_value(value: object) -> int:
    return int_value(value)


def _float_value(value: object) -> float:
    return float_value(value)
