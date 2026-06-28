from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .calibration_contract import calibration_status
from .claim_calibration import build_calibration_claim_evidence, calibration_claim_gate_reasons
from .datasets import is_negative_label, is_positive_label
from .json_types import object_list, object_value
from .source_claim_policy import (
    SourceClaimThresholds,
    build_source_claim_contract,
    source_attribution_policy_ready,
    source_eval_quality_reasons,
)
from .source_w7 import build_w7_source_attribution_gate


CLAIM_LEVELS = ["none", "local_smoke", "ai_detection", "source_hint", "source_attribution", "provenance_verified"]
CLAIM_RANK = {level: index for index, level in enumerate(CLAIM_LEVELS)}
CLAIM_STRENGTH_VERSION = "deepfake-lens-claim-strength-v1"
CLAIM_STRENGTH_LEVELS = ["L0", "L1", "L2", "L3", "L4", "L5"]
CLAIM_STRENGTH_RANK = {level: index for index, level in enumerate(CLAIM_STRENGTH_LEVELS)}
CLAIM_STRENGTH_EXPIRY_DAYS = 90
L3_MIN_SAMPLES = 100
L3_MIN_POSITIVE_SAMPLES = 100
L3_MIN_NEGATIVE_SAMPLES = 100
L3_MAX_FALSE_POSITIVE_RATE = 0.10
L3_MIN_AUROC = 0.75
L3_MIN_AVERAGE_PRECISION = 0.75
L4_MIN_SAMPLES = 500
L4_MIN_POSITIVE_SAMPLES = 500
L4_MIN_NEGATIVE_SAMPLES = 500
L4_MAX_FALSE_POSITIVE_RATE = 0.05
L4_MIN_RECALL = 0.50
L4_MIN_AUROC = 0.85
L4_MIN_AVERAGE_PRECISION = 0.85
L4_MIN_ROBUSTNESS_TRANSFORMS = 2
L4_MIN_ROBUSTNESS_SAMPLES_PER_TRANSFORM = 20
L4_MAX_ROBUSTNESS_FALSE_POSITIVE_RATE = 0.10
L4_MIN_ROBUSTNESS_RECALL = 0.40
L4_MIN_ROBUSTNESS_AUROC = 0.75
L4_MIN_ROBUSTNESS_AVERAGE_PRECISION = 0.75
L4_MIN_SOURCE_ROBUSTNESS_TOP1 = 0.50
MIN_SOURCE_ATTRIBUTION_SAMPLES = 10
MIN_SOURCE_TOP1_ACCURACY = 0.50
MIN_SOURCE_CLASSIFIED_RATE = 0.50
MAX_SOURCE_FALSE_ATTRIBUTION_RATE = 0.10
MAX_SOURCE_EXPECTED_CALIBRATION_ERROR = 0.20
CLAIM_STRENGTH_LABELS = {
    "L0": ("inconclusive", "판단 보류"),
    "L1": ("experimental_signal", "실험적 단서"),
    "L2": ("internal_triage_suspicion", "내부 선별용 의심"),
    "L3": ("calibrated_benchmark_suspicion", "보정된 벤치마크 기반 의심"),
    "L4": ("operational_triage_strong_suspicion", "운영 triage용 강한 의심"),
    "L5": ("external_forensic_or_legal_path", "제품 내부 claim 금지"),
}
CLAIM_ALLOWED_PHRASES = {
    "L0": [
        "현재 파일만으로는 판단할 단서가 부족합니다.",
        "메타데이터가 없다는 사실은 AI 생성/비생성 어느 쪽도 증명하지 않습니다.",
    ],
    "L1": [
        "AI 생성물에서 보이는 약한 통계 단서가 있습니다.",
        "검토 우선순위를 올릴 수 있는 실험적 신호입니다.",
    ],
    "L2": [
        "내부 triage 기준으로 AI/조작 의심 후보입니다.",
        "추가 확인이 필요한 파일로 분류할 수 있습니다.",
    ],
    "L3": [
        "이 threshold와 평가셋 기준에서 AI 생성 가능성이 높습니다.",
        "동일 평가 프로토콜에서는 보정된 의심 결과입니다.",
    ],
    "L4": [
        "운영 triage 기준에서 강한 AI/조작 의심입니다.",
        "복수 독립 증거 lane이 L4 기준을 통과했습니다.",
    ],
    "L5": ["제품 내부에서는 법적/감정 수준 주장을 하지 않습니다."],
}
CLAIM_FORBIDDEN_PHRASES = [
    "확실히 AI 생성입니다.",
    "증거상 조작이 확정입니다.",
    "법적으로 딥페이크입니다.",
    "confirmed AI-generated",
    "legal proof of deepfake",
]


def build_claim_policy_report(
    *,
    scan_path: Path | str | None = None,
    eval_path: Path | str | None = None,
    holdout_report_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    model_card_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
) -> dict[str, object]:
    scan = _read_json(scan_path)
    detection_eval = _read_json(eval_path)
    holdout_report = _read_json(holdout_report_path)
    source_eval = _read_json(source_eval_path)
    model_card = _read_json(model_card_path)
    benchmark = _read_json(benchmark_path)
    evidence: dict[str, object] = {
        "scan": _scan_evidence(scan_path, scan),
        "detection_eval": _detection_eval_evidence(eval_path, detection_eval, holdout_report_path, holdout_report),
        "source_eval": _source_eval_evidence(source_eval_path, source_eval),
        "model_card": _model_card_evidence(model_card_path, model_card),
        "benchmark": _benchmark_evidence(benchmark_path, benchmark),
    }
    source_claim_contract = build_source_claim_contract(
        _dict_field(evidence, "source_eval"),
        _dict_field(evidence, "model_card"),
        _source_claim_thresholds(),
    )
    claim_levels = _claim_levels(evidence)
    claim_strength = build_claim_strength(claim_levels=claim_levels, evidence=evidence)
    allowed_claims, blocked_claims, next_checks = _policy_decision(claim_levels, evidence)
    evidence_basis = _claim_evidence_basis(evidence)
    limitations = _claim_limitations(claim_strength, blocked_claims)
    why_not_stronger = _dedupe(
        [str(item) for item in _list_field(claim_strength, "blockers")]
        + [reason for item in blocked_claims if (reason := _block_reason(item))]
    )
    return {
        "version": "deepfake-lens-claim-policy-v1",
        "policy": {
            "levels": [
                {"level": "none", "meaning": "No claim beyond unsupported/unknown."},
                {"level": "local_smoke", "meaning": "Local tooling ran and produced parseable artifacts."},
                {"level": "ai_detection", "meaning": "Evidence can support AI-generated/suspicious content triage."},
                {"level": "source_hint", "meaning": "Metadata/provenance hints may name a possible tool, without proof."},
                {"level": "source_attribution", "meaning": "Closed-set source model claims require ready model and held-out evaluation."},
                {"level": "provenance_verified", "meaning": "Official local provenance verifier artifacts support the provenance claim."},
            ],
            "blocked_by_default": [
                "Exact generator proof for arbitrary stripped images.",
                "Watermark or C2PA verification without an official local verifier artifact.",
                "Production/source-release readiness from smoke tests or resubstitution metrics.",
            ],
        },
        "inputs": {
            "scan_path": str(scan_path) if scan_path else "",
            "eval_path": str(eval_path) if eval_path else "",
            "holdout_report_path": str(holdout_report_path) if holdout_report_path else "",
            "source_eval_path": str(source_eval_path) if source_eval_path else "",
            "model_card_path": str(model_card_path) if model_card_path else "",
            "benchmark_path": str(benchmark_path) if benchmark_path else "",
        },
        "evidence": evidence,
        "claim_levels": claim_levels,
        "source_claim_contract": source_claim_contract,
        "max_allowed_level": _max_allowed_level(claim_levels),
        "claim_level": claim_strength["level"],
        "evidence_basis": evidence_basis,
        "limitations": limitations,
        "allowed_wording": _list_field(claim_strength, "allowed_phrases"),
        "forbidden_wording": _list_field(claim_strength, "forbidden_phrases"),
        "why_not_stronger": why_not_stronger,
        "claim_artifact_manifest": _claim_artifact_manifest(evidence_basis),
        "recommended_wording": _claim_recommended_wording(claim_strength),
        "claim_strength": claim_strength,
        "allowed_claims": allowed_claims,
        "blocked_claims": blocked_claims,
        "next_checks": next_checks,
    }


def write_claim_policy_report(path: Path | str, **kwargs: Path | str | None) -> dict[str, object]:
    payload = build_claim_policy_report(**kwargs)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_claim_policy_markdown(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    claim_strength = _dict_field(payload, "claim_strength")
    evidence_basis = _dict_field(claim_strength, "evidence_basis")
    artifact_hashes = _dict_field(evidence_basis, "artifact_sha256")
    blockers = _list_field(claim_strength, "blockers")
    claim_level = str(payload.get("claim_level", payload.get("max_allowed_level", "none")))
    top_level_evidence_basis = _dict_field(payload, "evidence_basis")
    limitations = _list_field(payload, "limitations")
    recommended_wording = _list_field(payload, "recommended_wording")
    source_claim_contract = _dict_field(payload, "source_claim_contract")
    source_distinctions = _list_field(source_claim_contract, "distinctions")
    lines = [
        "# Deepfake Lens Claim Policy",
        "",
        f"- Version: `{payload.get('version', '')}`",
        f"- Claim level: `{claim_level}`",
        f"- Max allowed level: `{payload.get('max_allowed_level', 'none')}`",
        f"- Claim strength: `{claim_strength.get('level', 'L0')}` {claim_strength.get('label_ko', '')}",
        f"- Claim scope: `{claim_strength.get('scope', 'this_file')}`",
        f"- Claim expires: `{claim_strength.get('expires_at', '')}`",
        "",
        "## Claim Strength",
        "",
        f"- Why not stronger: {'; '.join(str(item) for item in blockers[:8])}",
        "",
        "### Allowed Wording",
        "",
    ]
    for phrase in _list_field(claim_strength, "allowed_phrases"):
        lines.append(f"- {phrase}")
    if top_level_evidence_basis:
        lines.extend(["", "## Evidence Basis", ""])
        for key, value in top_level_evidence_basis.items():
            lines.append(f"- `{key}`: `{value}`")
    if limitations:
        lines.extend(["", "## Limitations", ""])
        for item in limitations:
            lines.append(f"- {item}")
    if recommended_wording:
        lines.extend(["", "## Recommended Wording", ""])
        for item in recommended_wording:
            lines.append(f"- {item}")
    if source_claim_contract:
        lines.extend(["", "## Source Claim Contract", ""])
        lines.append(f"- Wording mode: `{source_claim_contract.get('wording_mode', 'source_hint_only')}`")
        lines.append(f"- Claim ceiling: `{source_claim_contract.get('claim_ceiling', 'source_hint')}`")
        lines.append(f"- Exact generator claim allowed: `{source_claim_contract.get('exact_generator_claim_allowed', False)}`")
        if source_distinctions:
            lines.append(f"- Distinctions: {', '.join(str(item) for item in source_distinctions)}")
    lines.extend(["", "### Forbidden Wording", ""])
    for phrase in _list_field(claim_strength, "forbidden_phrases"):
        lines.append(f"- {phrase}")
    lines.extend(["", "### Artifact Hashes", ""])
    for key, value in artifact_hashes.items():
        lines.append(f"- `{key}`: `{value}`")
    lines.extend(
        [
            "",
            "## Allowed Claims",
            "",
        ]
    )
    for claim in _list_field(payload, "allowed_claims"):
        lines.append(f"- {claim}")
    lines.extend(["", "## Blocked Claims", ""])
    for item in _list_field(payload, "blocked_claims"):
        block = _dict_value(item)
        if block:
            lines.append(f"- {block.get('claim', '')}: {block.get('reason', '')}")
    lines.extend(["", "## Next Checks", ""])
    for item in _list_field(payload, "next_checks"):
        lines.append(f"- {item}")
    _ = output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _read_json(path: Path | str | None) -> dict[str, object]:
    if not path:
        return {}
    try:
        payload = _load_json(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return _dict_value(payload)


def _load_json(text: str) -> object:
    return json.loads(text)


def _dict_value(value: object) -> dict[str, object]:
    return object_value(value)


def _list_value(value: object) -> list[object]:
    return object_list(value)


def _dict_field(payload: object, key: str) -> dict[str, object]:
    return _dict_value(_dict_value(payload).get(key))


def _list_field(payload: object, key: str) -> list[object]:
    return _list_value(_dict_value(payload).get(key))


def _int_value(value: object) -> int:
    parsed = _optional_int(value)
    return parsed if parsed is not None else 0


def build_claim_strength_for_evaluation(
    payload: dict[str, object],
    *,
    eval_path: Path | str | None = None,
    holdout_report_path: Path | str | None = None,
) -> dict[str, object]:
    """Build claim-strength metadata directly from an eval/holdout payload."""

    holdout_payload = payload if str(payload.get("version", "")).startswith("holdout-calibration-report") else {}
    eval_payload = {} if holdout_payload else payload
    evidence: dict[str, object] = {
        "scan": _scan_evidence(None, {}),
        "detection_eval": _detection_eval_evidence(
            eval_path if eval_payload else None,
            eval_payload,
            holdout_report_path if holdout_payload else None,
            holdout_payload,
        ),
        "source_eval": _source_eval_evidence(None, {}),
        "model_card": _model_card_evidence(None, {}),
        "benchmark": _benchmark_evidence(None, {}),
    }
    detection_eval = _dict_field(evidence, "detection_eval")
    samples = _int_value(detection_eval.get("samples"))
    positives = _int_value(detection_eval.get("positive_samples"))
    claim_levels = {
        "local_smoke": _level("local_smoke", samples > 0, "Evaluation contains labeled rows."),
        "ai_detection": _level("ai_detection", samples > 0 and positives > 0, "Evaluation contains positive AI/suspicious samples."),
        "source_hint": _level("source_hint", False, "Evaluation-only payload has no metadata source hints."),
        "source_attribution": _level("source_attribution", False, "Evaluation-only payload has no source-attribution model card/source-eval pair."),
        "provenance_verified": _level("provenance_verified", False, "Evaluation-only payload has no official provenance verifier rows."),
    }
    return build_claim_strength(claim_levels=claim_levels, evidence=evidence, scope="this_dataset")


def build_claim_strength(
    *,
    claim_levels: dict[str, dict[str, object]],
    evidence: dict[str, object],
    scope: str = "this_file",
    now: datetime | None = None,
) -> dict[str, object]:
    detection_eval = _dict_field(evidence, "detection_eval")
    level = "L0"
    if _allowed(claim_levels, "local_smoke") or bool(detection_eval.get("available")):
        level = "L1"
    if _allowed(claim_levels, "ai_detection") or _int_value(detection_eval.get("positive_samples")) > 0:
        level = "L2"

    l3_blockers = _detection_eval_gate_reasons(detection_eval, level="L3")
    if not l3_blockers and CLAIM_STRENGTH_RANK[level] < CLAIM_STRENGTH_RANK["L3"]:
        level = "L3"

    lanes = _independent_lanes(evidence, detection_eval=detection_eval)
    l4_blockers = _detection_eval_gate_reasons(detection_eval, level="L4")
    strong_lanes = [lane for lane in lanes if str(lane.get("strength")) in {"strong", "verified"}]
    if len(strong_lanes) < 2:
        l4_blockers.append("strong_independent_lanes_below_2")
    if not any(lane.get("lane") == "source_attribution" and lane.get("strength") == "strong" for lane in lanes):
        l4_blockers.append("strong_source_attribution_lane_missing")
    if not bool(detection_eval.get("robustness_passed", False)):
        l4_blockers.append("robustness_eval_missing_or_not_passed")
    if not l4_blockers:
        level = "L4"

    provenance_verified = bool(_allowed(claim_levels, "provenance_verified"))
    l5_blockers: list[str] = []
    if provenance_verified:
        level = "L5"

    blockers = l3_blockers if CLAIM_STRENGTH_RANK[level] < CLAIM_STRENGTH_RANK["L3"] else l5_blockers if level == "L5" else l4_blockers
    generated = now or datetime.now(timezone.utc).replace(microsecond=0)
    max_allowed_level = _max_allowed_level(claim_levels)
    label, label_ko = CLAIM_STRENGTH_LABELS[level]
    return {
        "version": CLAIM_STRENGTH_VERSION,
        "level": level,
        "label": label,
        "label_ko": label_ko,
        "scope": scope,
        "existing_policy_mapping": {
            "max_allowed_level": max_allowed_level,
            "mapped_level": _map_existing_policy_to_strength(max_allowed_level),
        },
        "evidence_basis": _claim_evidence_basis(evidence),
        "metrics": _claim_metrics(detection_eval),
        "independent_lanes": lanes,
        "allowed_phrases": list(CLAIM_ALLOWED_PHRASES[level]),
        "forbidden_phrases": list(CLAIM_FORBIDDEN_PHRASES),
        "blockers": _dedupe(blockers),
        "next_checks": _claim_next_checks(level, blockers),
        "expires_at": (generated + timedelta(days=CLAIM_STRENGTH_EXPIRY_DAYS)).date().isoformat(),
        "generated_at": generated.isoformat().replace("+00:00", "Z"),
    }


def has_affirmative_certainty_language(text: str) -> bool:
    lowered = text.lower()
    affirmative_markers = [
        "확정입니다",
        "확실히 ai 생성입니다",
        "증거상 조작이 확정",
        "법적으로 딥페이크",
        "confirmed ai-generated",
        "legal proof of deepfake",
    ]
    allowed_negative_markers = [
        "확정 판정이 아닙니다",
        "법적 확정 판정이 아닙니다",
        "not final truth",
        "not legal proof",
    ]
    if any(marker in lowered for marker in allowed_negative_markers):
        for marker in allowed_negative_markers:
            lowered = lowered.replace(marker, "")
    return any(marker in lowered for marker in affirmative_markers)


def _artifact_sha256(path: Path | str | None) -> str:
    if not path:
        return ""
    target = Path(path)
    try:
        return hashlib.sha256(target.read_bytes()).hexdigest()
    except OSError:
        return ""


def _detection_eval_evidence(
    eval_path: Path | str | None,
    eval_payload: Mapping[str, object],
    holdout_report_path: Path | str | None,
    holdout_payload: Mapping[str, object],
) -> dict[str, object]:
    if holdout_payload:
        valid_holdout_contract = str(holdout_payload.get("version", "")) == "holdout-calibration-report-v1"
        test_evaluation = _dict_field(holdout_payload, "test_evaluation")
        threshold_profile = _dict_field(holdout_payload, "threshold_profile")
        metrics = _dict_field(test_evaluation, "metrics")
        profile_metrics = _dict_field(threshold_profile, "updated_metrics")
        if profile_metrics:
            metrics = {**profile_metrics, **metrics}
        calibration_split = _string_list(holdout_payload.get("calibration_split"))
        test_split = _string_list(holdout_payload.get("test_split"))
        non_overlapping = bool(calibration_split and test_split and set(calibration_split).isdisjoint(set(test_split)))
        threshold = test_evaluation.get("threshold", holdout_payload.get("threshold"))
        threshold_source = test_evaluation.get("threshold_source", "holdout_calibration")
        root = holdout_payload.get("root", "")
        manifest = holdout_payload.get("manifest_path", "")
        artifact_hashes = {
            "holdout_report": _artifact_sha256(holdout_report_path),
        }
        if eval_path:
            artifact_hashes["eval"] = _artifact_sha256(eval_path)
        calibration_status_payload = calibration_status(holdout_payload)
        calibration_contract_required = any(key in holdout_payload for key in ("calibration_contract", "calibration_status", "manifest_sha256", "split_id"))
        integrity_reasons = _holdout_integrity_reasons(
            test_evaluation,
            metrics=metrics,
            threshold=threshold,
            required=calibration_contract_required,
        )
        return _normalized_detection_eval(
            available=True,
            evidence_contract="holdout_report" if valid_holdout_contract else "invalid_holdout_report",
            path=str(holdout_report_path) if holdout_report_path else "",
            metrics=metrics,
            threshold=threshold,
            threshold_source=threshold_source,
            root=root,
            manifest=manifest,
            split_filter=test_split,
            resubstitution=not non_overlapping,
            non_overlapping=non_overlapping,
            artifact_hashes=artifact_hashes,
            payload=_holdout_claim_payload(test_evaluation, threshold_profile),
            calibration_status_payload=calibration_status_payload,
            calibration_contract_required=calibration_contract_required,
            integrity_reasons=integrity_reasons,
        )
    if eval_payload:
        metrics = _dict_field(eval_payload, "metrics")
        threshold_source = str(eval_payload.get("threshold_source", ""))
        split_filter = _string_list(eval_payload.get("split_filter"))
        scope = _dict_field(eval_payload, "evaluation_scope")
        if scope:
            resubstitution = bool(scope.get("resubstitution", True))
            non_overlapping = not resubstitution
        else:
            non_overlapping = threshold_source == "holdout_calibration" and bool(split_filter)
            resubstitution = not non_overlapping
        dataset = _dict_field(eval_payload, "dataset")
        return _normalized_detection_eval(
            available=True,
            evidence_contract="eval_json",
            path=str(eval_path) if eval_path else "",
            metrics=metrics,
            threshold=eval_payload.get("threshold"),
            threshold_source=threshold_source,
            root=dataset.get("root", eval_payload.get("root", "")),
            manifest=eval_payload.get("manifest_path", ""),
            split_filter=split_filter,
            resubstitution=resubstitution,
            non_overlapping=non_overlapping,
            artifact_hashes={"eval": _artifact_sha256(eval_path)} if eval_path else {},
            payload=eval_payload,
            calibration_status_payload=calibration_status(eval_payload),
            calibration_contract_required=any(key in eval_payload for key in ("calibration_contract", "calibration_status", "manifest_sha256", "split_id")),
            integrity_reasons=[],
        )
    return _normalized_detection_eval(
        available=False,
        evidence_contract="none",
        path="",
        metrics={},
        threshold=None,
        threshold_source="",
        root="",
        manifest="",
        split_filter=[],
        resubstitution=True,
        non_overlapping=False,
        artifact_hashes={},
        payload={},
        calibration_status_payload={"status": "missing", "reasons": ["calibration_contract_missing"]},
        calibration_contract_required=False,
        integrity_reasons=[],
    )


def _holdout_claim_payload(test_evaluation: Mapping[str, object], threshold_profile: Mapping[str, object]) -> dict[str, object]:
    payload = dict(test_evaluation)
    profile_confidence = _dict_field(threshold_profile, "confidence_intervals")
    existing_confidence = _dict_field(payload, "confidence_intervals")
    if profile_confidence:
        payload["confidence_intervals"] = {**existing_confidence, **profile_confidence}
    profile_metrics = _dict_field(threshold_profile, "updated_metrics")
    if profile_metrics and not _dict_field(payload, "metrics"):
        payload["metrics"] = profile_metrics
    return payload


def _normalized_detection_eval(
    *,
    available: bool,
    evidence_contract: str,
    path: str,
    metrics: Mapping[str, object],
    threshold: object,
    threshold_source: object,
    root: object,
    manifest: object,
    split_filter: list[str],
    resubstitution: bool,
    non_overlapping: bool,
    artifact_hashes: dict[str, str],
    payload: Mapping[str, object],
    calibration_status_payload: Mapping[str, object],
    calibration_contract_required: bool,
    integrity_reasons: Sequence[str],
) -> dict[str, object]:
    true_positive = _metric_int(metrics, "true_positive")
    false_positive = _metric_int(metrics, "false_positive")
    true_negative = _metric_int(metrics, "true_negative")
    false_negative = _metric_int(metrics, "false_negative")
    positive_samples = true_positive + false_negative
    negative_samples = true_negative + false_positive
    distribution = _dict_field(payload, "score_distribution")
    readiness = _dict_field(payload, "calibration_readiness")
    if positive_samples == 0:
        positive_samples = _metric_int(distribution, "positive_samples") or _metric_int(readiness, "positive_samples")
    if negative_samples == 0:
        negative_samples = _metric_int(distribution, "negative_samples") or _metric_int(readiness, "negative_samples")
    samples = _metric_int(metrics, "samples") or positive_samples + negative_samples
    artifact_hashes = {key: value for key, value in artifact_hashes.items() if value}
    threshold_source_text = str(threshold_source or "")
    calibration_claim = build_calibration_claim_evidence(
        payload,
        threshold_source=threshold_source_text,
        split_filter=split_filter,
        non_overlapping=non_overlapping,
    )
    return {
        "available": available,
        "evidence_contract": evidence_contract,
        "path": path,
        "artifact_sha256": artifact_hashes,
        "root": str(root or ""),
        "manifest_path": str(manifest or ""),
        "split_filter": split_filter,
        "threshold": _optional_int(threshold),
        "threshold_source": threshold_source_text,
        "resubstitution": bool(resubstitution),
        "non_overlapping": bool(non_overlapping),
        "calibration_claim": calibration_claim,
        "samples": samples,
        "positive_samples": positive_samples,
        "negative_samples": negative_samples,
        "true_positive": true_positive,
        "false_positive": false_positive,
        "true_negative": true_negative,
        "false_negative": false_negative,
        "precision": _metric_float(metrics, "precision"),
        "recall": _metric_float(metrics, "recall"),
        "false_positive_rate": _metric_float(metrics, "false_positive_rate"),
        "false_negative_rate": _metric_float(metrics, "false_negative_rate"),
        "expected_calibration_error": _metric_float(metrics, "expected_calibration_error", "ece"),
        "auroc": _metric_float(metrics, "auroc"),
        "average_precision": _metric_float(metrics, "average_precision"),
        "confidence_intervals": _dict_field(payload, "confidence_intervals"),
        "target_false_positive_rate": _metric_float(payload, "calibration_target_false_positive_rate", "target_false_positive_rate"),
        "calibration_status": _dict_value(calibration_status_payload),
        "calibration_contract_required": calibration_contract_required,
        "integrity_reasons": list(integrity_reasons),
        "robustness_passed": _robustness_passed(payload),
    }


def _holdout_integrity_reasons(
    test_evaluation: Mapping[str, object],
    *,
    metrics: Mapping[str, object],
    threshold: object,
    required: bool,
) -> list[str]:
    if not required:
        return []
    rows = _list_field(test_evaluation, "items")
    if not rows:
        return ["holdout_eval_rows_missing"]
    recomputed = _confusion_from_eval_rows(rows, threshold=threshold)
    reasons: list[str] = []
    for key in ("samples", "true_positive", "false_positive", "true_negative", "false_negative"):
        if _int_value(metrics.get(key)) != recomputed[key]:
            reasons.append(f"holdout_eval_metrics_mismatch_{key}")
    return reasons


def _confusion_from_eval_rows(rows: Sequence[object], *, threshold: object) -> dict[str, int]:
    threshold_value = _optional_int(threshold)
    counts = {"samples": 0, "true_positive": 0, "false_positive": 0, "true_negative": 0, "false_negative": 0}
    for item in rows:
        row = _dict_value(item)
        label = str(row.get("label", "unknown"))
        if not (is_positive_label(label) or is_negative_label(label)):
            continue
        predicted = str(row.get("predicted", "")).lower()
        if predicted == "ai":
            predicted_positive = True
        elif predicted == "real":
            predicted_positive = False
        elif threshold_value is not None:
            predicted_positive = _int_value(row.get("score")) >= threshold_value
        else:
            continue
        counts["samples"] += 1
        if is_positive_label(label) and predicted_positive:
            counts["true_positive"] += 1
        elif is_positive_label(label) and not predicted_positive:
            counts["false_negative"] += 1
        elif is_negative_label(label) and predicted_positive:
            counts["false_positive"] += 1
        elif is_negative_label(label) and not predicted_positive:
            counts["true_negative"] += 1
    return counts


def _claim_evidence_basis(evidence: Mapping[str, object]) -> dict[str, object]:
    scan = _dict_field(evidence, "scan")
    detection_eval = _dict_field(evidence, "detection_eval")
    source_eval = _dict_field(evidence, "source_eval")
    model_card = _dict_field(evidence, "model_card")
    benchmark = _dict_field(evidence, "benchmark")
    hashes: dict[str, object] = {}
    for key, source in (
        ("scan", scan),
        ("eval", detection_eval),
        ("source_eval", source_eval),
        ("model_card", model_card),
        ("benchmark", benchmark),
    ):
        artifact_hash = source.get("artifact_sha256")
        artifact_hash_map = _dict_value(artifact_hash)
        if artifact_hash_map:
            hashes.update({f"{key}:{hash_key}": hash_value for hash_key, hash_value in artifact_hash_map.items() if hash_value})
        elif artifact_hash:
            hashes[key] = artifact_hash
    return {
        "scan_path": scan.get("path", ""),
        "eval_path": detection_eval.get("path", ""),
        "benchmark_path": benchmark.get("path", ""),
        "model_card_path": model_card.get("path", ""),
        "source_eval_path": source_eval.get("path", ""),
        "threshold": detection_eval.get("threshold"),
        "threshold_source": detection_eval.get("threshold_source", ""),
        "threshold_calibration": detection_eval.get("calibration_claim", {}),
        "dataset": detection_eval.get("root", ""),
        "split": detection_eval.get("split_filter", []),
        "artifact_sha256": hashes,
    }


def _claim_artifact_manifest(evidence_basis: Mapping[str, object]) -> dict[str, object]:
    hashes = _dict_value(evidence_basis.get("artifact_sha256"))
    artifacts = [
        {
            "name": str(name),
            "sha256": str(value),
        }
        for name, value in sorted(hashes.items())
        if value
    ]
    return {
        "version": "deepfake-lens-claim-artifact-manifest-v1",
        "available": bool(artifacts),
        "artifacts": artifacts,
    }


def _claim_limitations(claim_strength: Mapping[str, object], blocked_claims: Sequence[object]) -> list[str]:
    level = str(claim_strength.get("level", "L0"))
    summary_by_level = {
        "L0": "unsupported",
        "L1": "experimental signal",
        "L2": "internal triage suspicion",
        "L3": "calibrated triage",
        "L4": "independently benchmarked",
        "L5": "provenance/watermark verified",
    }
    limitations = [summary_by_level.get(level, "unsupported")]
    limitations.extend(str(item) for item in _list_field(claim_strength, "blockers"))
    limitations.extend(reason for item in blocked_claims if (reason := _block_reason(item)))
    return _dedupe(limitations)


def _claim_recommended_wording(claim_strength: Mapping[str, object]) -> list[str]:
    level = str(claim_strength.get("level", "L0"))
    summary_by_level = {
        "L0": "unsupported",
        "L1": "experimental signal",
        "L2": "internal triage suspicion",
        "L3": "operational triage",
        "L4": "independently benchmarked",
        "L5": "official verifier",
    }
    wording = [summary_by_level.get(level, "unsupported")]
    wording.extend(str(item) for item in _list_field(claim_strength, "allowed_phrases"))
    deduped = _dedupe(wording)
    return deduped or ["unsupported"]


def _claim_metrics(detection_eval: Mapping[str, object]) -> dict[str, object]:
    return {
        "samples": _int_value(detection_eval.get("samples")),
        "positive_samples": _int_value(detection_eval.get("positive_samples")),
        "negative_samples": _int_value(detection_eval.get("negative_samples")),
        "true_positive": _int_value(detection_eval.get("true_positive")),
        "false_positive": _int_value(detection_eval.get("false_positive")),
        "true_negative": _int_value(detection_eval.get("true_negative")),
        "false_negative": _int_value(detection_eval.get("false_negative")),
        "false_positive_rate": detection_eval.get("false_positive_rate"),
        "false_negative_rate": detection_eval.get("false_negative_rate"),
        "recall": detection_eval.get("recall"),
        "expected_calibration_error": detection_eval.get("expected_calibration_error"),
        "auroc": detection_eval.get("auroc"),
        "average_precision": detection_eval.get("average_precision"),
    }


def _detection_eval_gate_reasons(detection_eval: Mapping[str, object], *, level: str) -> list[str]:
    if not detection_eval.get("available"):
        return ["missing_heldout_eval_artifact"]
    reasons: list[str] = []
    minimum_samples = L4_MIN_SAMPLES if level == "L4" else L3_MIN_SAMPLES
    minimum_positive = L4_MIN_POSITIVE_SAMPLES if level == "L4" else L3_MIN_POSITIVE_SAMPLES
    minimum_negative = L4_MIN_NEGATIVE_SAMPLES if level == "L4" else L3_MIN_NEGATIVE_SAMPLES
    max_fpr = L4_MAX_FALSE_POSITIVE_RATE if level == "L4" else L3_MAX_FALSE_POSITIVE_RATE
    min_auroc = L4_MIN_AUROC if level == "L4" else L3_MIN_AUROC
    min_ap = L4_MIN_AVERAGE_PRECISION if level == "L4" else L3_MIN_AVERAGE_PRECISION
    reasons.extend(calibration_claim_gate_reasons(detection_eval))
    if bool(detection_eval.get("resubstitution", True)) or not bool(detection_eval.get("non_overlapping", False)):
        reasons.append("eval_is_resubstitution_or_missing_non_overlap")
    if str(detection_eval.get("evidence_contract", "")) != "holdout_report":
        reasons.append("missing_holdout_report_contract")
    calibration_status_payload = _dict_field(detection_eval, "calibration_status")
    calibration_state = str(calibration_status_payload.get("status", ""))
    if calibration_state == "stale":
        reasons.append("stale_calibration")
        reasons.extend(f"stale_calibration_{item}" for item in _string_list(calibration_status_payload.get("reasons")))
    elif bool(detection_eval.get("calibration_contract_required", False)) and calibration_state != "current":
        reasons.append("missing_calibration")
        reasons.extend(f"missing_calibration_{item}" for item in _string_list(calibration_status_payload.get("reasons")))
    if bool(detection_eval.get("calibration_contract_required", False)):
        reasons.extend(_string_list(detection_eval.get("integrity_reasons")))
    if _int_value(detection_eval.get("samples")) < minimum_samples:
        reasons.append(f"sample_count_below_{minimum_samples}")
    if _int_value(detection_eval.get("positive_samples")) < minimum_positive:
        reasons.append(f"positive_sample_count_below_{minimum_positive}")
    if _int_value(detection_eval.get("negative_samples")) < minimum_negative:
        reasons.append(f"negative_sample_count_below_{minimum_negative}")
    fpr = _optional_float(detection_eval.get("false_positive_rate"))
    if fpr is None:
        reasons.append("false_positive_rate_missing")
    elif fpr > max_fpr:
        reasons.append(f"false_positive_rate_above_{max_fpr:.2f}")
    auroc = _optional_float(detection_eval.get("auroc"))
    if auroc is None:
        reasons.append("auroc_missing")
    elif auroc < min_auroc:
        reasons.append(f"auroc_below_{min_auroc:.2f}")
    average_precision = _optional_float(detection_eval.get("average_precision"))
    if average_precision is None:
        reasons.append("average_precision_missing")
    elif average_precision < min_ap:
        reasons.append(f"average_precision_below_{min_ap:.2f}")
    if level == "L4":
        recall = _optional_float(detection_eval.get("recall"))
        if recall is None:
            reasons.append("recall_missing")
        elif recall < L4_MIN_RECALL:
            reasons.append(f"recall_below_{L4_MIN_RECALL:.2f}")
    artifact_hashes = detection_eval.get("artifact_sha256")
    if not any(_dict_value(artifact_hashes).values()):
        reasons.append("artifact_sha256_missing")
    return reasons


def _independent_lanes(evidence: Mapping[str, object], *, detection_eval: Mapping[str, object]) -> list[dict[str, object]]:
    scan = _dict_field(evidence, "scan")
    source_eval = _dict_field(evidence, "source_eval")
    model_card = _dict_field(evidence, "model_card")
    verified_provenance_rows = _int_value(scan.get("verified_provenance_rows"))
    lanes = [
        _lane(
            "metadata_provenance",
            (
                "weak"
                if verified_provenance_rows or _int_value(scan.get("source_hint_rows")) or _int_value(scan.get("unverified_provenance_rows"))
                else "none"
            ),
            "metadata/provenance hints and verifier rows",
        ),
        _lane(
            "local_or_external_detector",
            (
                "strong"
                if not _detection_eval_gate_reasons(detection_eval, level="L3")
                else "weak"
                if _int_value(scan.get("ai_detection_rows")) or _int_value(detection_eval.get("positive_samples"))
                else "none"
            ),
            "scan/eval AI detection evidence",
        ),
        _lane(
            "source_attribution",
            (
                "strong"
                if _source_attribution_policy_ready(source_eval, model_card)
                else "weak"
                if _int_value(scan.get("source_attribution_rows"))
                else "none"
            ),
            "closed-set source attribution evidence",
        ),
        _lane(
            "official_provenance_or_watermark",
            "verified" if verified_provenance_rows else "none",
            "official local provenance/watermark verifier artifact",
        ),
    ]
    return [lane for lane in lanes if lane["strength"] != "none"]


def _lane(lane: str, strength: str, detail: str) -> dict[str, object]:
    return {"lane": lane, "strength": strength, "detail": detail}


def _map_existing_policy_to_strength(max_allowed_level: str) -> str:
    if max_allowed_level == "none":
        return "L0"
    if max_allowed_level == "local_smoke":
        return "L1"
    if max_allowed_level in {"ai_detection", "source_hint", "source_attribution", "provenance_verified"}:
        return "L2"
    return "L0"


def _source_attribution_policy_ready(source_eval: Mapping[str, object], model_card: Mapping[str, object]) -> bool:
    return source_attribution_policy_ready(source_eval, model_card, _source_claim_thresholds())


def _source_claim_thresholds() -> SourceClaimThresholds:
    return SourceClaimThresholds(
        min_samples=MIN_SOURCE_ATTRIBUTION_SAMPLES,
        min_top1_accuracy=MIN_SOURCE_TOP1_ACCURACY,
        min_classified_rate=MIN_SOURCE_CLASSIFIED_RATE,
        max_false_attribution_rate=MAX_SOURCE_FALSE_ATTRIBUTION_RATE,
        max_expected_calibration_error=MAX_SOURCE_EXPECTED_CALIBRATION_ERROR,
    )


def _claim_next_checks(level: str, blockers: list[str]) -> list[str]:
    checks: list[str] = []
    if CLAIM_STRENGTH_RANK[level] < CLAIM_STRENGTH_RANK["L3"]:
        checks.append("Attach a non-overlapping held-out eval or holdout calibration report before using L3 wording.")
    if any("artifact_sha256" in blocker for blocker in blockers):
        checks.append("Persist exact eval/model-card artifacts and their SHA-256 hashes under artifacts/claim-strength/.")
    if any("sample_count" in blocker for blocker in blockers):
        checks.append("Increase positive/negative held-out samples before raising claim strength.")
    if level != "L4":
        checks.append("Keep L4 hidden until robustness and independent-lane gates pass.")
    checks.append("Do not use legal certainty language from local model output.")
    return _dedupe(checks)


def _metric_float(payload: Mapping[str, object], *names: str) -> float | None:
    for name in names:
        value = payload.get(name)
        parsed = _optional_float(value)
        if parsed is not None:
            return parsed
    return None


def _metric_int(payload: Mapping[str, object], *names: str) -> int:
    for name in names:
        parsed = _optional_int(payload.get(name))
        if parsed is not None:
            return parsed
    return 0


def _optional_int(value: object) -> int | None:
    parsed = _optional_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def _string_list(value: object) -> list[str]:
    items = _list_value(value)
    if items:
        return [str(item) for item in items if str(item)]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return []


def _robustness_passed(payload: Mapping[str, object]) -> bool:
    robustness = _dict_field(payload, "robustness")
    transforms = _dict_field(payload, "robustness_by_transform")
    source_robustness = _dict_field(payload, "source_robustness")
    if robustness:
        return _detector_robustness_passed(robustness)
    if transforms:
        return _detector_robustness_passed(transforms)
    if source_robustness:
        return _source_robustness_passed(source_robustness)
    return False


def _detector_robustness_passed(payload: dict[str, object]) -> bool:
    rows = _sample_metric_rows(payload)
    passing_rows: list[dict[str, object]] = []
    for row in rows:
        samples = _int_value(row.get("samples"))
        if samples < L4_MIN_ROBUSTNESS_SAMPLES_PER_TRANSFORM:
            continue
        fpr = _optional_float(row.get("false_positive_rate"))
        recall = _optional_float(row.get("recall"))
        auroc = _optional_float(row.get("auroc"))
        average_precision = _optional_float(row.get("average_precision"))
        if fpr is None or recall is None or auroc is None or average_precision is None:
            continue
        if (
            fpr <= L4_MAX_ROBUSTNESS_FALSE_POSITIVE_RATE
            and recall >= L4_MIN_ROBUSTNESS_RECALL
            and auroc >= L4_MIN_ROBUSTNESS_AUROC
            and average_precision >= L4_MIN_ROBUSTNESS_AVERAGE_PRECISION
        ):
            passing_rows.append(row)
    return len(passing_rows) >= L4_MIN_ROBUSTNESS_TRANSFORMS


def _source_robustness_passed(payload: dict[str, object]) -> bool:
    rows = _sample_metric_rows(payload)
    passing_rows: list[dict[str, object]] = []
    for row in rows:
        samples = _int_value(row.get("samples"))
        top1 = _optional_float(row.get("top1_accuracy"))
        classified = _optional_float(row.get("classified_rate"))
        if samples >= L4_MIN_ROBUSTNESS_SAMPLES_PER_TRANSFORM and top1 is not None and top1 >= L4_MIN_SOURCE_ROBUSTNESS_TOP1 and (classified is None or classified >= MIN_SOURCE_CLASSIFIED_RATE):
            passing_rows.append(row)
    return len(passing_rows) >= L4_MIN_ROBUSTNESS_TRANSFORMS


def _sample_metric_rows(payload: Mapping[str, object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for value in payload.values():
        row = _dict_value(value)
        if "samples" in row:
            rows.append(row)
    return rows


def _scan_evidence(path: Path | str | None, payload: dict[str, object]) -> dict[str, object]:
    items = _list_field(payload, "items")
    analyzed = 0
    ai_detection_rows = 0
    source_hint_rows = 0
    verified_provenance_rows = 0
    unverified_provenance_rows = 0
    source_attribution_rows = 0
    for item in items:
        row = _dict_value(item)
        if not row:
            continue
        result = _dict_field(row, "result")
        if not result:
            continue
        analyzed += 1
        if str(result.get("content_class", "")) == "ai_generated" or _int_value(result.get("ai_score", result.get("score", 0))) >= 35:
            ai_detection_rows += 1
        source_guess = _dict_field(result, "source_guess")
        if source_guess and str(source_guess.get("confidence", "unknown")) in {"medium", "high"}:
            source_hint_rows += 1
        if str(result.get("source_attribution_label", "")) and str(result.get("source_attribution_label", "")) != str(source_guess.get("label", "")):
            source_attribution_rows += 1
        provenance = _dict_field(result, "content_provenance")
        status = str(provenance.get("status", "missing")) if provenance else "missing"
        if status == "verified" and _has_official_verified_provenance(provenance):
            verified_provenance_rows += 1
        elif status in {"present_unverified", "tampered", "stripped"}:
            unverified_provenance_rows += 1
    return {
        "path": str(path) if path else "",
        "artifact_sha256": _artifact_sha256(path),
        "available": bool(payload),
        "analyzed_items": analyzed,
        "ai_detection_rows": ai_detection_rows,
        "source_hint_rows": source_hint_rows,
        "source_attribution_rows": source_attribution_rows,
        "verified_provenance_rows": verified_provenance_rows,
        "unverified_provenance_rows": unverified_provenance_rows,
    }


def _has_official_verified_provenance(provenance: dict[str, object]) -> bool:
    report_state = str(provenance.get("report_state", ""))
    if report_state and report_state != "provenance_verified":
        return False
    if not bool(provenance.get("official_verifier_used", False)):
        return False
    for evidence in _list_field(provenance, "verification_evidence"):
        row = _dict_value(evidence)
        if row.get("source") == "official_verifier" and row.get("status") == "verified" and len(str(row.get("raw_output_sha256", ""))) == 64:
            return True
    c2pa = _dict_field(provenance, "c2pa_verification")
    if c2pa.get("status") == "verified" and len(str(c2pa.get("raw_output_sha256", ""))) == 64:
        return True
    watermark = _dict_field(provenance, "watermark_verification")
    return bool(watermark.get("status") == "verified" and len(str(watermark.get("raw_output_sha256", ""))) == 64)


def _source_eval_evidence(path: Path | str | None, payload: dict[str, object]) -> dict[str, object]:
    scope = _dict_field(payload, "evaluation_scope")
    metrics = _dict_field(payload, "metrics")
    calibration = _dict_field(payload, "calibration_metrics")
    open_set_gate = _dict_field(payload, "open_set_gate")
    heldout_gate = _dict_field(payload, "heldout_claim_gate")
    w7_gate = _dict_field(payload, "w7_source_attribution_gate")
    robustness = _dict_field(heldout_gate, "robustness_transform_report")
    source_claim_policy = _dict_field(payload, "source_claim_policy")
    if payload and not w7_gate:
        w7_gate = build_w7_source_attribution_gate(payload)
    unknown_behavior = _dict_field(payload, "unknown_source_behavior")
    evidence: dict[str, object] = {
        "path": str(path) if path else "",
        "artifact_sha256": _artifact_sha256(path),
        "available": bool(payload),
        "samples": _int_value(payload.get("samples")),
        "resubstitution": bool(scope.get("resubstitution", True)) if payload else True,
        "heldout_claim_gate_available": bool(heldout_gate),
        "heldout_claim_gate_passed": bool(heldout_gate.get("source_attribution_allowed", False)),
        "heldout_claim_gate_blockers": _string_list(heldout_gate.get("blockers")),
        "heldout_claim_gate_claim_ceiling": str(heldout_gate.get("max_allowed_claim", "")),
        "w7_source_attribution_gate_available": bool(w7_gate),
        "w7_source_attribution_allowed": bool(w7_gate.get("source_attribution_allowed", False)),
        "w7_exact_generator_naming_allowed": bool(w7_gate.get("exact_generator_naming_allowed", False)),
        "w7_source_attribution_gate_blockers": _string_list(w7_gate.get("blockers")),
        "w7_source_attribution_gate": w7_gate,
        "open_set_gate_available": bool(open_set_gate),
        "open_set_gate_passed": bool(open_set_gate.get("passed", False)),
        "open_set_gate_blockers": _string_list(open_set_gate.get("blockers")),
        "robustness_transform_report_available": bool(robustness.get("available", False)),
        "robustness_transform_report_passed": bool(robustness.get("passed", False)),
        "robustness_transform_report_blockers": _string_list(robustness.get("blockers")),
        "source_claim_policy_available": bool(source_claim_policy),
        "source_claim_policy_allowed": bool(
            source_claim_policy.get("allowed", source_claim_policy.get("source_attribution_allowed", False))
        ),
        "source_claim_policy_blockers": _string_list(source_claim_policy.get("blockers")),
        "unknown_source_behavior": unknown_behavior,
        "top1_accuracy": metrics.get("top1_accuracy"),
        "top3_accuracy": metrics.get("top3_accuracy"),
        "classified_rate": metrics.get("classified_rate"),
        "open_set_false_attribution_rate": metrics.get("open_set_false_attribution_rate"),
        "open_set_unknown_recall": metrics.get("open_set_unknown_recall"),
        "expected_calibration_error": calibration.get("expected_calibration_error", metrics.get("source_expected_calibration_error")),
    }
    evidence["quality_gate_reasons"] = _source_eval_quality_reasons(evidence)
    return evidence


def _model_card_evidence(path: Path | str | None, payload: dict[str, object]) -> dict[str, object]:
    model = _dict_field(payload, "model")
    claims = _dict_field(payload, "claims")
    return {
        "path": str(path) if path else "",
        "artifact_sha256": _artifact_sha256(path),
        "available": bool(payload),
        "model_ready": bool(model.get("ready", False)),
        "ready_blockers": [str(item) for item in _list_field(model, "ready_blockers")],
        "allowed_count": len(_list_field(claims, "allowed")),
        "forbidden_count": len(_list_field(claims, "forbidden")),
    }


def _benchmark_evidence(path: Path | str | None, payload: dict[str, object]) -> dict[str, object]:
    rows = _list_field(payload, "rows")
    claimable_rows = [row for row in rows if bool(_dict_value(row).get("claimable", False))]
    return {
        "path": str(path) if path else "",
        "artifact_sha256": _artifact_sha256(path),
        "available": bool(payload),
        "rows": len(rows),
        "claimable_rows": len(claimable_rows),
    }


def _claim_levels(evidence: Mapping[str, object]) -> dict[str, dict[str, object]]:
    scan = _dict_field(evidence, "scan")
    source_eval = _dict_field(evidence, "source_eval")
    model_card = _dict_field(evidence, "model_card")
    benchmark = _dict_field(evidence, "benchmark")
    return {
        "local_smoke": _level("local_smoke", bool(scan.get("available") or source_eval.get("available") or model_card.get("available") or benchmark.get("available")), "At least one local artifact was parsed."),
        "ai_detection": _level("ai_detection", _int_value(scan.get("ai_detection_rows")) > 0, "Scan contains AI/suspicious content rows."),
        "source_hint": _level("source_hint", _int_value(scan.get("source_hint_rows")) > 0 or _int_value(scan.get("unverified_provenance_rows")) > 0, "Scan has metadata/provenance hints, but hints are not proof."),
        "source_attribution": _level(
            "source_attribution",
            _source_attribution_policy_ready(source_eval, model_card),
            "Closed-set source attribution requires a ready model card, held-out source-eval, and minimum quality gates.",
        ),
        "provenance_verified": _level("provenance_verified", _int_value(scan.get("verified_provenance_rows")) > 0, "Official local provenance verifier artifacts are present."),
    }


def _level(level: str, allowed: bool, reason: str) -> dict[str, object]:
    return {"level": level, "allowed": bool(allowed), "rank": CLAIM_RANK[level], "reason": reason}


def _policy_decision(
    claim_levels: dict[str, dict[str, object]],
    evidence: Mapping[str, object],
) -> tuple[list[str], list[dict[str, str]], list[str]]:
    allowed: list[str] = []
    blocked: list[dict[str, str]] = []
    next_checks: list[str] = []

    if _allowed(claim_levels, "local_smoke"):
        allowed.append("Local artifacts can be described as parsed and reproducible smoke evidence.")
    else:
        blocked.append(_block("Any detection or source claim", "local_smoke", "No parseable local artifact was provided."))
        next_checks.append("Run scan/eval/model-card first and pass the artifact to claim-policy.")

    if _allowed(claim_levels, "ai_detection"):
        allowed.append("AI-generated/suspicious content triage may be reported with score, limitations, and next checks.")
    else:
        blocked.append(_block("AI-generated detection claim", "ai_detection", "No scan row supports an AI/suspicious content claim."))
        next_checks.append("Run scan with pixel/model/provenance evidence on representative files.")

    if _allowed(claim_levels, "source_hint"):
        allowed.append("Possible generator/tool hints may be reported as metadata/provenance hints only.")
        blocked.append(_block("Exact generator proof from source hints", "source_attribution", "Metadata and unverified provenance are spoofable."))
    else:
        blocked.append(_block("Generator/source hint claim", "source_hint", "No medium/high source hint or provenance hint was found."))

    if _allowed(claim_levels, "source_attribution"):
        allowed.append("Closed-set source-attribution claims may be made for the documented model classes and held-out evaluation scope.")
    else:
        source_eval = _dict_field(evidence, "source_eval")
        model_card = _dict_field(evidence, "model_card")
        reasons: list[str] = []
        if not model_card.get("model_ready"):
            reasons.append("model card is missing or model_ready=false")
        if not source_eval.get("available"):
            reasons.append("source-eval artifact is missing")
        if source_eval.get("resubstitution", True):
            reasons.append("source-eval is resubstitution/same-data")
        reasons.extend(_source_eval_quality_reasons(source_eval))
        blocked.append(_block("Closed-set source attribution", "source_attribution", "; ".join(reasons) or "Required source evidence is incomplete."))
        next_checks.append("Provide a ready model card and held-out source-eval with top-1, open-set, calibration, and reject-rate metrics above policy thresholds.")

    if _allowed(claim_levels, "provenance_verified"):
        allowed.append("Verified provenance may be reported for rows with official local verifier artifacts.")
    else:
        blocked.append(_block("C2PA/Content Credentials/SynthID verified provenance", "provenance_verified", "No official local verifier artifact with verified status was found."))
        next_checks.append("Add official verifier sidecars before using verified provenance language.")

    blocked.append(_block("Pixel-only exact generator proof for arbitrary stripped images", "source_attribution", "Pixel-only evidence is closed-set and must be bounded by held-out validation."))
    return _dedupe(allowed), _dedupe_blocks(blocked), _dedupe(next_checks)


def _source_eval_quality_reasons(source_eval: Mapping[str, object]) -> list[str]:
    return source_eval_quality_reasons(source_eval, _source_claim_thresholds())


def _optional_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str | bytes | int | float):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _allowed(claim_levels: dict[str, dict[str, object]], key: str) -> bool:
    return bool(claim_levels.get(key, {}).get("allowed", False))


def _block(claim: str, required_level: str, reason: str) -> dict[str, str]:
    return {"claim": claim, "required_level": required_level, "reason": reason}


def _block_reason(item: object) -> str:
    return str(_dict_value(item).get("reason", ""))


def _max_allowed_level(claim_levels: dict[str, dict[str, object]]) -> str:
    max_level = "none"
    for key, item in claim_levels.items():
        if bool(item.get("allowed", False)) and CLAIM_RANK[key] > CLAIM_RANK[max_level]:
            max_level = key
    return max_level


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            output.append(item)
    return output


def _dedupe_blocks(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    output: list[dict[str, str]] = []
    for item in items:
        key = (item.get("claim", ""), item.get("reason", ""))
        if key not in seen:
            seen.add(key)
            output.append(item)
    return output
