from __future__ import annotations

from collections.abc import Iterable

from .json_types import object_list, object_value


RELEASE_GATE_BLOCKER_IDS = {
    "missing_metric_delta_evidence",
    "stale_benchmark_artifact",
    "hidden_test_leakage",
    "unsupported_optional_verifier_treated_as_pass",
}


def build_release_gate_blockers(
    benchmark: dict[str, object],
    release: dict[str, object],
    claim: dict[str, object],
    metric_delta: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    if _strong_claim_requested(claim):
        if not _metric_delta_evidence_passed(benchmark, metric_delta or {}):
            blockers.append(
                _blocker(
                    "missing_metric_delta_evidence",
                    "high",
                    "detector performance",
                    "missing metric-delta evidence",
                    "Generate held-out metric delta evidence against the frozen baseline before L3/L4 readiness.",
                )
            )
        if _benchmark_is_stale(benchmark):
            blockers.append(
                _blocker(
                    "stale_benchmark_artifact",
                    "high",
                    "detector performance",
                    "stale benchmark artifact",
                    "Regenerate benchmark/readiness artifacts from fresh held-out evidence.",
                )
            )
        if _hidden_test_leakage_detected(benchmark):
            blockers.append(
                _blocker(
                    "hidden_test_leakage",
                    "high",
                    "evidence split",
                    "hidden-test leakage detected",
                    "Remove hidden/final test data from calibration, tuning, and readiness-raising evidence.",
                )
            )
    if _unsupported_optional_verifier_treated_as_pass((release, claim, benchmark)):
        blockers.append(
            _blocker(
                "unsupported_optional_verifier_treated_as_pass",
                "high",
                "provenance verifier",
                "unsupported optional verifier treated as pass",
                "Mark unsupported optional verifiers unavailable; they cannot raise readiness or claim strength.",
            )
        )
    return blockers


def _metric_delta_evidence_passed(benchmark: dict[str, object], metric_delta: dict[str, object]) -> bool:
    return _metric_delta_passed(benchmark) or _metric_delta_payload_passed(metric_delta)


def _metric_delta_passed(benchmark: dict[str, object]) -> bool:
    delta = _dict_value(benchmark.get("metric_delta"))
    return _metric_delta_payload_passed(delta)


def _metric_delta_payload_passed(delta: dict[str, object]) -> bool:
    return str(delta.get("status", "")).lower() in {"improved", "pass", "passed", "non_regression", "present"}


def _benchmark_is_stale(benchmark: dict[str, object]) -> bool:
    freshness = _dict_value(benchmark.get("freshness"))
    return bool(benchmark.get("stale")) or str(freshness.get("status", "")).lower() == "stale"


def _hidden_test_leakage_detected(benchmark: dict[str, object]) -> bool:
    leakage = _dict_value(benchmark.get("split_leakage"))
    status = str(leakage.get("status", "")).lower()
    return "leak" in status or "hidden" in status


def _unsupported_optional_verifier_treated_as_pass(payloads: Iterable[object]) -> bool:
    for payload in payloads:
        if _payload_has_unsupported_verifier_pass(payload):
            return True
    return False


def _payload_has_unsupported_verifier_pass(value: object) -> bool:
    mapping = _dict_value(value)
    if mapping:
        status = str(mapping.get("status", "")).lower()
        treated_as_pass = bool(mapping.get("treated_as_pass") or mapping.get("accepted_as_pass"))
        if status in {"unsupported", "unavailable", "missing"} and treated_as_pass:
            return True
        return any(_payload_has_unsupported_verifier_pass(item) for item in mapping.values())
    return any(_payload_has_unsupported_verifier_pass(item) for item in _list_value(value))


def _strong_claim_requested(claim: dict[str, object]) -> bool:
    strength = _dict_value(claim.get("claim_strength"))
    level = str(strength.get("level") or claim.get("claim_level") or "")
    return level in {"L3", "L4"}


def _blocker(blocker_id: str, severity: str, area: str, blocker: str, remediation: str) -> dict[str, object]:
    return {"id": blocker_id, "severity": severity, "area": area, "blocker": blocker, "remediation": remediation}


def _dict_value(value: object) -> dict[str, object]:
    return object_value(value)


def _list_value(value: object) -> list[object]:
    return object_list(value)
