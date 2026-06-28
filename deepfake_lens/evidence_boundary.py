from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Final

from .json_types import float_value, object_rows, object_value


BOUNDARY_VERSION: Final = "deepfake-lens-evidence-boundary-v1"
BOUNDARY_CLAIM_PHRASE: Final = "public-data validation is possible; strong detector reliability is not yet supported"
_JSON_LOADS: Final[Callable[[str], object]] = json.loads
_FORBIDDEN_MARKDOWN_CLAIMS: Final = (
    (re.compile(r"commercial[- ]grade reliability", flags=re.IGNORECASE), "strong reliability wording"),
    (re.compile(r"commercial[- ]grade detector", flags=re.IGNORECASE), "strong detector wording"),
    (re.compile(r"perfect detector", flags=re.IGNORECASE), "unsupported detector wording"),
)


def build_evidence_boundary_report(readiness_path: Path | str) -> dict[str, object]:
    path = Path(readiness_path)
    readiness, errors = _read_readiness(path)
    if errors:
        return {
            "version": BOUNDARY_VERSION,
            "status": "blocked_missing_evidence",
            "pipeline_status": "blocked_missing_evidence",
            "claim_status": "not_commercial_grade",
            "readiness_path": str(path),
            "boundary_statement": BOUNDARY_CLAIM_PHRASE,
            "weak_lanes": [
                {
                    "lane": "readiness",
                    "status": "missing",
                    "reason": "readiness artifact is missing or unreadable",
                    "severity": "high",
                }
            ],
            "evidence_errors": errors,
            "blocked_claims": _blocked_claims(),
        }

    weak_lanes = _weak_lanes(readiness)
    return {
        "version": BOUNDARY_VERSION,
        "status": "ok",
        "pipeline_status": _pipeline_status(readiness),
        "claim_status": _claim_status(readiness),
        "readiness_path": str(path),
        "readiness_decision": str(readiness.get("decision", "unknown")),
        "overall_status": str(readiness.get("overall_status", "unknown")),
        "overall_score": float_value(readiness.get("overall_score")),
        "boundary_statement": BOUNDARY_CLAIM_PHRASE,
        "weak_lanes": weak_lanes,
        "working_lanes": object_rows(readiness.get("working_lanes")),
        "unsupported_lanes": object_rows(readiness.get("unsupported_lanes")),
        "claim_controls": {
            "strong_claims_allowed": False if _claim_status(readiness) == "not_commercial_grade" else True,
            "exact_generator_from_pixels_allowed": False,
            "remote_verification_required_for_watermark_claims": True,
        },
        "blocked_claims": _blocked_claims(),
    }


def write_evidence_boundary_report(readiness_path: Path | str, output_path: Path | str) -> dict[str, object]:
    payload = build_evidence_boundary_report(readiness_path)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_evidence_boundary_markdown(output_path: Path | str, report: dict[str, object]) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    weak_lanes = object_rows(report.get("weak_lanes"))
    lines = [
        "# Deepfake Lens Evidence Boundary",
        "",
        f"Boundary: {BOUNDARY_CLAIM_PHRASE}.",
        "",
        f"- Pipeline status: `{report.get('pipeline_status', 'unknown')}`",
        f"- Claim status: `{report.get('claim_status', 'unknown')}`",
        f"- Readiness decision: `{report.get('readiness_decision', 'unknown')}`",
        "",
        "## Weak Or Sample-Only Lanes",
    ]
    if weak_lanes:
        for lane in weak_lanes:
            name = str(lane.get("lane", "unknown"))
            status = str(lane.get("status", "unknown"))
            reason = _markdown_safe(lane.get("reason", "no reason recorded"))
            lines.append(f"- `{name}` / `{status}`: {reason}")
    else:
        lines.append("- None recorded.")
    lines.extend(
        [
            "",
            "## Claim Controls",
            "- Public dataset validation may be reported when artifact paths and hashes are present.",
            "- Strong detector conclusions stay blocked until held-out metric gates pass.",
            "- Pixel-only source or generator names remain hypotheses unless provenance or provider verification supports them.",
            "",
        ]
    )
    _ = path.write_text("\n".join(lines), encoding="utf-8")


def _read_readiness(path: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    if not path.exists():
        return {}, [{"path": str(path), "error": "missing readiness artifact"}]
    try:
        payload = _JSON_LOADS(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [{"path": str(path), "error": str(exc)}]
    readiness = object_value(payload)
    if not readiness:
        return {}, [{"path": str(path), "error": "readiness artifact is not a JSON object"}]
    return readiness, []


def _pipeline_status(readiness: dict[str, object]) -> str:
    decision = str(readiness.get("decision", "")).lower()
    overall_status = str(readiness.get("overall_status", "")).lower()
    if decision in {"sample_only", "limited_pilot", "ready"} or overall_status in {"sample_ready", "ready"}:
        return "public_validation_ready"
    if object_rows(readiness.get("working_lanes")):
        return "public_validation_ready"
    return "blocked"


def _claim_status(readiness: dict[str, object]) -> str:
    decision = str(readiness.get("decision", "")).lower()
    score = float_value(readiness.get("overall_score"))
    if decision == "ready" and bool(readiness.get("score_target_supported")) and score >= 9.5:
        return "strong_claim_candidate"
    return "not_commercial_grade"


def _weak_lanes(readiness: dict[str, object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for blocker in object_rows(readiness.get("blockers")):
        rows.append(
            {
                "lane": str(blocker.get("area", "readiness")),
                "status": "blocked",
                "severity": str(blocker.get("severity", "unknown")),
                "reason": str(blocker.get("blocker", "")),
                "remediation": str(blocker.get("remediation", "")),
            }
        )
    for lane in object_rows(readiness.get("unsupported_lanes")):
        rows.append(
            {
                "lane": str(lane.get("lane", "unknown")),
                "status": str(lane.get("status", "unsupported")),
                "severity": "medium",
                "reason": str(lane.get("reason", lane.get("evidence", ""))),
            }
        )
    for lane in object_rows(readiness.get("working_lanes")):
        status = str(lane.get("status", "")).lower()
        if any(marker in status for marker in ("sample", "limited", "unsupported")):
            rows.append(
                {
                    "lane": str(lane.get("lane", "unknown")),
                    "status": str(lane.get("status", "unknown")),
                    "severity": "low",
                    "reason": str(lane.get("evidence", "sample-only lane")),
                }
            )
    modality = object_value(readiness.get("modality_readiness"))
    for name, raw_lane in modality.items():
        lane = object_value(raw_lane)
        status = str(lane.get("status", "")).lower()
        if status and status not in {"l3", "l4", "ready", "verified"}:
            rows.append(
                {
                    "lane": name,
                    "status": str(lane.get("status", "unknown")),
                    "severity": "medium",
                    "reason": str(lane.get("evidence", "readiness gate is below L3")),
                }
            )
    detector = object_value(object_value(readiness.get("sub_scores")).get("detector_performance"))
    if detector and float_value(detector.get("score")) < 8.5:
        rows.append(
            {
                "lane": "detector_performance",
                "status": str(detector.get("status", "below-gate")),
                "severity": "medium",
                "reason": str(detector.get("evidence", "detector performance is below the pilot gate")),
            }
        )
    return _dedupe_rows(rows)


def _dedupe_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[tuple[str, str, str]] = set()
    deduped: list[dict[str, object]] = []
    for row in rows:
        key = (str(row.get("lane", "")), str(row.get("status", "")), str(row.get("reason", "")))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def _blocked_claims() -> list[str]:
    return [
        "strong detector conclusion before held-out L3/L4 metric gates pass",
        "exact generator or source attribution from pixel evidence alone",
        "watermark or provenance verification without configured verifier evidence",
        "video or audio conclusion from sample-only frame or clip counts",
    ]


def _markdown_safe(value: object) -> str:
    text = str(value)
    for pattern, replacement in _FORBIDDEN_MARKDOWN_CLAIMS:
        text = pattern.sub(replacement, text)
    return text
