from __future__ import annotations

from .json_types import JsonObject, float_value, int_value, object_list, object_rows, object_value


GOVERNANCE_VERSION = "deepfake-lens-claim-strength-governance-v1"
PUBLIC_GATE_VERSION = "deepfake-lens-required-public-dataset-gate-v1"
PUBLIC_REQUIRED_DATASETS = ("AIGC", "Defactify", "ForgeSpectrum", "X-AIGD")
PUBLIC_MIN_RECALL = 0.50
PUBLIC_MAX_FALSE_POSITIVE_RATE = 0.10
PUBLIC_MIN_POSITIVE_SAMPLES = 500
PUBLIC_MIN_NEGATIVE_SAMPLES = 500


def required_public_dataset_gate(benchmark: JsonObject) -> JsonObject:
    rows: list[dict[str, object]] = []
    blockers: list[str] = []
    seen_required_datasets: set[str] = set()
    for row in object_rows(benchmark.get("rows")):
        dataset = _candidate_required_dataset_name(row)
        if not dataset:
            continue
        has_public_proof = _has_required_public_dataset_proof(row)
        if dataset in PUBLIC_REQUIRED_DATASETS and has_public_proof:
            seen_required_datasets.add(dataset)
        checked = _checked_public_row(dataset, row, has_public_proof=has_public_proof)
        rows.append(checked)
        blockers.extend(str(item.get("blocker", "")) for item in object_rows(checked.get("blocker_rows")))
    missing_required_datasets = [dataset for dataset in PUBLIC_REQUIRED_DATASETS if dataset not in seen_required_datasets]
    blockers.extend(f"{dataset}: required_dataset_missing" for dataset in missing_required_datasets)

    return {
        "version": PUBLIC_GATE_VERSION,
        "passed": bool(rows) and not blockers,
        "status": "passed" if rows and not blockers else "failed",
        "required_datasets": list(PUBLIC_REQUIRED_DATASETS),
        "missing_required_datasets": missing_required_datasets,
        "checked_rows": rows,
        "blockers": blockers,
    }


def build_claim_strength_governance(
    modality_readiness: dict[str, JsonObject],
    public_dataset_gate: JsonObject,
) -> JsonObject:
    l4_lanes = [
        name
        for name in ("image", "video", "audio")
        if str(object_value(modality_readiness.get(name)).get("status", "")) in {"L4", "L4.5"}
    ]
    public_gate_passed = _public_dataset_gate_passed(public_dataset_gate)
    global_blockers = _global_commercial_grade_blockers(l4_lanes, public_gate_passed)
    global_allowed = not global_blockers
    narrow_allowed = len(l4_lanes) == 1 and public_gate_passed
    max_scope = _max_claim_scope(l4_lanes, global_allowed, narrow_allowed)
    return {
        "version": GOVERNANCE_VERSION,
        "claim_ladder": {
            "L0": "none",
            "L1": "metadata/provenance hint or local smoke only",
            "L2": "local calibrated smoke or internal triage suspicion",
            "L3": "held-out lane claim",
            "L4": "independently reviewed strong lane",
        },
        "required_public_dataset_gate": public_dataset_gate,
        "commercial_grade_contract": {
            "l4_modality_lanes": l4_lanes,
            "narrow_l4_claim_allowed": narrow_allowed,
            "global_commercial_grade_allowed": global_allowed,
            "global_commercial_grade_blockers": global_blockers,
            "max_claim_scope": max_scope,
        },
        "recommended_wording": _recommended_wording(public_gate_passed, l4_lanes, global_allowed, narrow_allowed),
        "forbidden_wording": [
            "Do not claim global commercial-grade readiness from one L4 lane.",
            "Do not let aggregate score hide failed required public datasets.",
            "Do not use legal certainty or universal deepfake detection language.",
        ],
    }


def public_dataset_gate_failed(public_dataset_gate: JsonObject) -> bool:
    return not _public_dataset_gate_passed(public_dataset_gate)


def public_dataset_gate_passed(public_dataset_gate: JsonObject) -> bool:
    return _public_dataset_gate_passed(public_dataset_gate)


def _checked_public_row(dataset: str, row: dict[str, object], *, has_public_proof: bool) -> dict[str, object]:
    blockers: list[str] = []
    if not has_public_proof:
        blockers.append(f"{dataset}: required_dataset_metadata_missing")
    positive_samples = int_value(row.get("positive_samples"))
    negative_samples = int_value(row.get("negative_samples"))
    if positive_samples < PUBLIC_MIN_POSITIVE_SAMPLES:
        blockers.append(f"{dataset}: positive_sample_count_below_{PUBLIC_MIN_POSITIVE_SAMPLES}")
    if negative_samples < PUBLIC_MIN_NEGATIVE_SAMPLES:
        blockers.append(f"{dataset}: negative_sample_count_below_{PUBLIC_MIN_NEGATIVE_SAMPLES}")
    recall = _recall(row)
    if recall < PUBLIC_MIN_RECALL:
        blockers.append(f"{dataset}: recall_below_{PUBLIC_MIN_RECALL:.2f}")
    fpr = _optional_float(row.get("false_positive_rate"))
    if fpr is None:
        blockers.append(f"{dataset}: false_positive_rate_missing")
    elif fpr > PUBLIC_MAX_FALSE_POSITIVE_RATE:
        blockers.append(f"{dataset}: false_positive_rate_above_{PUBLIC_MAX_FALSE_POSITIVE_RATE:.2f}")
    return {
        "dataset": dataset,
        "name": str(row.get("name", dataset)),
        "samples": int_value(row.get("samples")),
        "positive_samples": positive_samples,
        "negative_samples": negative_samples,
        "recall": recall,
        "false_positive_rate": fpr,
        "passed": not blockers,
        "blocker_rows": [{"blocker": blocker} for blocker in blockers],
    }


def _candidate_required_dataset_name(row: dict[str, object]) -> str:
    text = " ".join(str(row.get(key, "")) for key in ("dataset", "name", "source", "id"))
    normalized = _normalize(text)
    for dataset in PUBLIC_REQUIRED_DATASETS:
        if _normalize(dataset) in normalized:
            return dataset
    if bool(row.get("required_public_dataset")) and text.strip():
        return text.strip()
    return ""


def _has_required_public_dataset_proof(row: dict[str, object]) -> bool:
    return row.get("required_public_dataset") is True


def _public_dataset_gate_passed(public_dataset_gate: dict[str, object]) -> bool:
    if str(public_dataset_gate.get("version", "")) != PUBLIC_GATE_VERSION:
        return False
    if public_dataset_gate.get("passed") is not True:
        return False
    if str(public_dataset_gate.get("status", "")) != "passed":
        return False
    if object_list(public_dataset_gate.get("blockers")):
        return False
    if object_list(public_dataset_gate.get("missing_required_datasets")):
        return False
    required_datasets = {str(item) for item in object_list(public_dataset_gate.get("required_datasets"))}
    if required_datasets != set(PUBLIC_REQUIRED_DATASETS):
        return False
    checked_required_datasets: set[str] = set()
    for row in object_rows(public_dataset_gate.get("checked_rows")):
        dataset = str(row.get("dataset", ""))
        if dataset not in PUBLIC_REQUIRED_DATASETS:
            continue
        if not _checked_public_row_passed(row):
            return False
        checked_required_datasets.add(dataset)
    return checked_required_datasets == set(PUBLIC_REQUIRED_DATASETS)


def _checked_public_row_passed(row: dict[str, object]) -> bool:
    if row.get("passed") is not True:
        return False
    if object_list(row.get("blocker_rows")):
        return False
    if int_value(row.get("positive_samples")) < PUBLIC_MIN_POSITIVE_SAMPLES:
        return False
    if int_value(row.get("negative_samples")) < PUBLIC_MIN_NEGATIVE_SAMPLES:
        return False
    if _recall(row) < PUBLIC_MIN_RECALL:
        return False
    fpr = _optional_float(row.get("false_positive_rate"))
    return fpr is not None and fpr <= PUBLIC_MAX_FALSE_POSITIVE_RATE


def _recall(row: dict[str, object]) -> float:
    recall = _optional_float(row.get("recall"))
    if recall is not None:
        return recall
    false_negative_rate = _optional_float(row.get("false_negative_rate"))
    if false_negative_rate is not None:
        return max(0.0, 1.0 - false_negative_rate)
    return 0.0


def _optional_float(value: object) -> float | None:
    parsed = float_value(value)
    if parsed == 0.0 and value not in (0, 0.0, "0", "0.0"):
        return None
    return parsed


def _global_commercial_grade_blockers(l4_lanes: list[str], public_gate_passed: bool) -> list[str]:
    blockers: list[str] = []
    if len(l4_lanes) < 2:
        blockers.append("l4_modality_lanes_below_2")
    if not public_gate_passed:
        blockers.append("required_public_dataset_gate_failed")
    return blockers


def _max_claim_scope(l4_lanes: list[str], global_allowed: bool, narrow_allowed: bool) -> str:
    if global_allowed:
        return "global_multimodal_commercial_grade"
    if narrow_allowed:
        return f"{l4_lanes[0]}_lane_only"
    return "sample_only"


def _recommended_wording(
    public_gate_passed: bool,
    l4_lanes: list[str],
    global_allowed: bool,
    narrow_allowed: bool,
) -> list[str]:
    if not public_gate_passed:
        return [
            "Validation is possible on supplied artifacts, but reliability not supported for required public datasets.",
            "Keep readiness and report wording at sample-only until failed public dataset rows pass sample/recall/FPR gates.",
        ]
    if global_allowed:
        return ["Multiple L4 modality lanes still require release review before any commercial-grade wording."]
    if narrow_allowed:
        return [f"Strong wording is limited to the {l4_lanes[0]} lane; global commercial-grade wording remains blocked."]
    return ["Use sample-only or held-out lane wording; commercial-grade wording is not supported."]


def _normalize(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())
