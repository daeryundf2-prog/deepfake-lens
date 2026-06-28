from __future__ import annotations

import hashlib
import json
from html import escape
from pathlib import Path

from .datasets import audit_dataset, discover_dataset
from .png import read_png_metadata
from .json_types import object_value
from .provenance_lanes import build_provenance_lanes, canonical_provenance_status, provenance_status_contract
from .provenance_w6 import build_w6_conflict_rows, build_w6_contract, render_w6_conflicts_markdown
from .provenance_verifier_contracts import verifier_profile
from .provenance_verifiers import run_c2pa_verifier, run_watermark_verifier


def build_provenance_report(root: Path | str, *, recursive: bool = True) -> dict[str, object]:
    summary, records = discover_dataset(root, recursive=recursive)
    audit = audit_dataset(root, recursive=recursive)
    generators = _counts(record.generator or "unknown-generator" for record in records)
    licenses = _counts(record.license or "missing" for record in records)
    missing = [
        {
            "path": record.path,
            "missing": [
                name
                for name, value in (
                    ("license", record.license),
                    ("generator", record.generator),
                    ("source", record.source),
                    ("split", "" if record.split == "unspecified" else record.split),
                )
                if not value
            ],
        }
        for record in records
        if not record.license or not record.generator or record.split == "unspecified"
    ]
    return {
        "version": "dataset-provenance-report-v1",
        "root": str(Path(root)),
        "summary": summary.to_json(),
        "audit_issues": audit.issues,
        "counts": {
            "sources": dict(sorted(summary.sources.items())),
            "splits": dict(sorted(summary.splits.items())),
            "generators": generators,
            "licenses": licenses,
        },
        "metadata_coverage": audit.metadata_coverage,
        "duplicate_groups": audit.duplicate_groups,
        "perceptual_duplicate_groups": audit.perceptual_duplicate_groups,
        "missing_metadata": missing[:500],
        "notes": [
            "Use this report before training so generator/source/license imbalance is visible.",
            "Missing license metadata should block redistribution claims until resolved.",
            "Perceptual duplicates can indicate leakage even when file hashes differ.",
        ],
    }


def write_provenance_report(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_provenance_html(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary_value = payload.get("summary")
    counts_value = payload.get("counts")
    issues_value = payload.get("audit_issues")
    missing_value = payload.get("missing_metadata")
    summary = {str(key): value for key, value in summary_value.items()} if isinstance(summary_value, dict) else {}
    counts = {str(key): value for key, value in counts_value.items()} if isinstance(counts_value, dict) else {}
    issues = issues_value if isinstance(issues_value, list) else []
    missing = missing_value if isinstance(missing_value, list) else []
    html = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Dataset Provenance</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    pre {{ white-space: pre-wrap; }}
  </style>
</head>
<body>
  <h1>Dataset Provenance</h1>
  <p>Root: {escape(str(payload.get("root", "")))}</p>
  <p>Total={escape(str(summary.get("total", 0)))} positive={escape(str(summary.get("positive", 0)))} negative={escape(str(summary.get("negative", 0)))}</p>
  <h2>Audit Issues</h2>
  <ul>{"".join(f"<li>{escape(str(issue))}</li>" for issue in issues)}</ul>
  <h2>Counts</h2>
  <pre>{escape(json.dumps(counts, ensure_ascii=False, indent=2))}</pre>
  <h2>Missing Metadata</h2>
  <table>
    <thead><tr><th>file</th><th>missing</th></tr></thead>
    <tbody>{"".join(_missing_row(row) for row in missing if isinstance(row, dict))}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(html, encoding="utf-8")


CONTENT_PROVENANCE_VERSION = "content-provenance-report-v1"
CONTENT_PROVENANCE_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
CONTENT_PROVENANCE_VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
OFFICIAL_C2PA_VERIFIERS = {
    "c2patool",
    "content-credentials-verify",
    "content credentials verify",
    "adobe content authenticity",
    "c2pa-js",
}
PROVENANCE_MARKERS = (
    "c2pa",
    "content credentials",
    "contentcredentials",
    "contentauthenticity",
    "claim_generator",
    "manifest_store",
    "adobe:contentauthenticity",
)
SYNTHID_MARKERS = ("synthid", "google watermark", "synth id")
SYNTHETIC_MARKERS = (
    "ai generated",
    "synthetic",
    "generated by",
    "openai",
    "dall-e",
    "sora",
    "firefly",
    "imagen",
    "gemini",
    "stable diffusion",
)


def inspect_content_provenance(
    path: Path | str,
    *,
    metadata: dict[str, str] | None = None,
    metadata_bytes: int = 4 * 1024 * 1024,
    use_official_verifiers: bool = False,
    c2pa_tool: str | None = None,
    watermark_command: str | None = None,
    verifier_timeout_seconds: float = 30.0,
) -> dict[str, object]:
    file_path = Path(path)
    metadata_payload = dict(metadata or {})
    local_metadata = _read_local_metadata(file_path, metadata_bytes=metadata_bytes)
    if local_metadata:
        for key, value in local_metadata.items():
            metadata_payload.setdefault(key, value)
    sidecar_payloads = _read_content_sidecars(file_path)
    sidecar_signals = [_sidecar_signal(candidate, payload) for candidate, payload in sidecar_payloads]
    metadata_signals = _metadata_signals(metadata_payload)
    c2pa_verification: dict[str, object]
    if use_official_verifiers:
        c2pa_verification = run_c2pa_verifier(file_path, tool=c2pa_tool, timeout_seconds=verifier_timeout_seconds)
    else:
        c2pa_verification = {
            "status": "not_attempted",
            "available": False,
            "attempted": False,
            "verifier": "c2patool",
            "kind": "c2pa_trust",
            "limitation_code": "verifier_not_requested",
            "reason": "official verifier execution was not requested",
            "verifier_profile": verifier_profile(
                kind="c2pa_trust",
                status="unsupported",
                availability_status="not_configured",
                configured=False,
                requested=c2pa_tool or "c2patool",
            ),
        }
    watermark_verification = run_watermark_verifier(file_path, command_template=watermark_command, timeout_seconds=verifier_timeout_seconds)
    verifier_signals = _official_verifier_signals(c2pa_verification, watermark_verification)
    signals = [*metadata_signals, *sidecar_signals, *verifier_signals]
    synthid_detected = any(signal.get("type") == "synthid" for signal in signals)
    synthetic_likely = any(_contains_any(str(signal.get("evidence", "")).lower(), SYNTHETIC_MARKERS) for signal in signals)
    status = _content_provenance_status([*sidecar_signals, *verifier_signals], signals)
    official_verifier_used = any(bool(signal.get("official_verifier_used")) for signal in [*sidecar_signals, *verifier_signals])
    lane_contract = build_provenance_lanes(
        signals=signals,
        c2pa_verification=c2pa_verification,
        watermark_verification=watermark_verification,
        official_verifiers_requested=use_official_verifiers,
        watermark_command_configured=bool(watermark_command),
    )
    canonical_status = canonical_provenance_status(
        {
            "status": status,
            "report_state": lane_contract["report_state"],
            "synthetic_media_likely": synthetic_likely or synthid_detected,
            "c2pa_verification": c2pa_verification,
            "watermark_verification": watermark_verification,
        }
    )
    status_contract = provenance_status_contract(canonical_status)
    w6_contract = build_w6_contract(
        status=status,
        canonical_status=canonical_status,
        report_state=str(lane_contract["report_state"]),
        c2pa_verification=object_value(c2pa_verification),
        watermark_verification=object_value(watermark_verification),
    )
    if w6_contract["conflict_policy"] == "review_needed" and canonical_status == "conflict":
        c2pa_verification = _with_conflicting_verifier_profile(c2pa_verification)
        watermark_verification = _with_conflicting_verifier_profile(watermark_verification)
    verification_evidence = _verification_evidence(sidecar_signals, c2pa_verification, watermark_verification)

    limitations = [
        "Deepfake Lens는 로컬 파일/sidecar 단서를 읽지만 C2PA 신뢰 체인을 자체 검증하지 않습니다.",
        "SynthID나 유사 워터마크는 공식 로컬 verifier 없이는 검증 완료로 표시하지 않습니다.",
    ]
    if use_official_verifiers and c2pa_verification.get("status") == "unsupported":
        limitations.append("c2patool이 설치되어 있지 않아 C2PA trust 검증을 실행하지 못했습니다.")
    if watermark_verification.get("status") == "unsupported" and synthid_detected:
        limitations.append("SynthID 단서는 있지만 로컬/공식 watermark verifier 명령이 연결되지 않았습니다.")
    if not official_verifier_used and status == "present_unverified":
        limitations.append("공식 verifier 산출물이 없어 provenance 존재 신호만 보고합니다.")
    if status == "missing":
        limitations.append("metadata가 제거되었거나 원본 export가 아닐 수 있으므로 missing은 비AI 증거가 아닙니다.")

    return {
        "version": "content-provenance-v1",
        "path": str(file_path),
        "available": status not in {"missing"},
        "status": status,
        **status_contract,
        **w6_contract,
        "report_state": lane_contract["report_state"],
        "provenance_type": _provenance_type(signals),
        "official_verifier_used": official_verifier_used,
        "synthetic_media_likely": synthetic_likely or synthid_detected,
        "signals": signals[:20],
        "sidecars": [str(candidate) for candidate, _ in sidecar_payloads],
        "verification_evidence": verification_evidence,
        "provenance_evidence_lanes": lane_contract["provenance_evidence_lanes"],
        "provider_provenance_slots": lane_contract["provider_provenance_slots"],
        "c2pa_verification": c2pa_verification,
        "watermark_verification": {**watermark_verification, "synthid_signal_detected": synthid_detected},
        "limitations": limitations,
    }


def build_content_provenance_report(
    root: Path | str,
    *,
    recursive: bool = True,
    metadata_bytes: int = 4 * 1024 * 1024,
    use_official_verifiers: bool = False,
    c2pa_tool: str | None = None,
    watermark_command: str | None = None,
    verifier_timeout_seconds: float = 30.0,
) -> dict[str, object]:
    root_path = Path(root)
    paths = list(_iter_content_provenance_paths(root_path, recursive=recursive))
    items = [
        inspect_content_provenance(
            path,
            metadata_bytes=metadata_bytes,
            use_official_verifiers=use_official_verifiers,
            c2pa_tool=c2pa_tool,
            watermark_command=watermark_command,
            verifier_timeout_seconds=verifier_timeout_seconds,
        )
        for path in paths
    ]
    status_counts = _counts(str(item.get("status", "missing")) for item in items)
    canonical_status_counts = _counts(str(item.get("canonical_status", "missing")) for item in items)
    w6_state_counts = _counts(str(item.get("w6_state", "not_present")) for item in items)
    type_counts = _counts(str(item.get("provenance_type", "none")) for item in items)
    evidence_items = [evidence for item in items for evidence in _list_dict_field(item, "verification_evidence")]
    conflict_rows = build_w6_conflict_rows([object_value(item) for item in items])
    release_gate = _external_verification_release_gate(items, conflict_count=len(conflict_rows))
    return {
        "version": CONTENT_PROVENANCE_VERSION,
        "root": str(root_path),
        "recursive": recursive,
        "verifier_config": {
            "official_verifiers_requested": use_official_verifiers,
            "c2pa_tool": c2pa_tool or "c2patool",
            "watermark_command_configured": bool(watermark_command),
            "timeout_seconds": verifier_timeout_seconds,
        },
        "summary": {
            "files": len(items),
            "with_provenance_signals": sum(1 for item in items if item.get("available")),
            "verified": status_counts.get("verified", 0),
            "tampered": status_counts.get("tampered", 0),
            "stripped": status_counts.get("stripped", 0),
            "present_unverified": status_counts.get("present_unverified", 0),
            "missing": status_counts.get("missing", 0),
            "canonical_status_counts": canonical_status_counts,
            "canonical_verified_synthetic": canonical_status_counts.get("verified_synthetic", 0),
            "canonical_verified_camera_or_edit_history": canonical_status_counts.get("verified_camera_or_edit_history", 0),
            "canonical_present_unverified": canonical_status_counts.get("present_unverified", 0),
            "canonical_missing": canonical_status_counts.get("missing", 0),
            "canonical_verifier_unavailable": canonical_status_counts.get("verifier_unavailable", 0),
            "canonical_conflict": canonical_status_counts.get("conflict", 0),
            "w6_state_counts": w6_state_counts,
            "w6_verified_positive": w6_state_counts.get("verified_positive", 0),
            "w6_present_unverified": w6_state_counts.get("present_unverified", 0),
            "w6_tampered": w6_state_counts.get("tampered", 0),
            "w6_not_present": w6_state_counts.get("not_present", 0),
            "w6_tool_unavailable": w6_state_counts.get("tool_unavailable", 0),
            "w6_parse_error": w6_state_counts.get("parse_error", 0),
            "w6_conflicts": len(conflict_rows),
            "verification_evidence_items": len(evidence_items),
            "official_verifier_verified": sum(
                1
                for item in items
                if any(
                    isinstance(evidence, dict) and evidence.get("source") == "official_verifier" and evidence.get("status") == "verified"
                    for evidence in _list_dict_field(item, "verification_evidence")
                )
            ),
            "external_verification_release_status": release_gate["status"],
            "external_verification_wording_mode": release_gate["wording_mode"],
        },
        "external_verification_release_gate": release_gate,
        "status_counts": status_counts,
        "w6_state_counts": w6_state_counts,
        "w6_conflicts": conflict_rows,
        "type_counts": type_counts,
        "items": items,
        "notes": [
            "C2PA/Content Credentials verified 상태는 공식 verifier 산출물 sidecar가 있을 때만 표시합니다.",
            "SynthID는 탐지 단서만 표시하고 공식 verifier 없이는 watermark verification을 주장하지 않습니다.",
            "missing은 provenance가 없다는 뜻이지 사람이 만든 파일이라는 뜻은 아닙니다.",
        ],
    }


def write_content_provenance_report(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_content_provenance_conflicts(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_w6_conflicts_markdown(object_value(payload)), encoding="utf-8")


def _counts(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[str(value)] = counts.get(str(value), 0) + 1
    return dict(sorted(counts.items()))


def _missing_row(row: dict[str, object]) -> str:
    missing = row.get("missing", [])
    missing_text = ", ".join(str(value) for value in missing) if isinstance(missing, list) else str(missing)
    return f"<tr><td>{escape(str(row.get('path', '')))}</td><td>{escape(missing_text)}</td></tr>"


def _list_dict_field(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _iter_content_provenance_paths(root: Path, *, recursive: bool):
    if root.is_file():
        if root.suffix.lower() in CONTENT_PROVENANCE_IMAGE_EXTENSIONS | CONTENT_PROVENANCE_VIDEO_EXTENSIONS:
            yield root
        return
    iterator = root.rglob("*") if recursive else root.iterdir()
    for path in iterator:
        if path.is_file() and path.suffix.lower() in CONTENT_PROVENANCE_IMAGE_EXTENSIONS | CONTENT_PROVENANCE_VIDEO_EXTENSIONS and not _is_content_sidecar(path):
            yield path


def _read_local_metadata(path: Path, *, metadata_bytes: int) -> dict[str, str]:
    try:
        data = path.read_bytes()[:metadata_bytes]
    except OSError:
        return {}
    metadata: dict[str, str] = {}
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        metadata.update(read_png_metadata(data))
    header_text = _extract_header_text(data)
    if header_text:
        metadata["header.text"] = header_text
    return metadata


def _extract_header_text(data: bytes) -> str:
    text = data[:65536].decode("latin-1", errors="ignore")
    compact = "".join(char if char.isprintable() or char.isspace() else " " for char in text)
    compact = " ".join(compact.split())
    return compact[:4096]


def _metadata_signals(metadata: dict[str, str]) -> list[dict[str, object]]:
    signals: list[dict[str, object]] = []
    for key, value in metadata.items():
        if _path_like_metadata_key(key):
            continue
        evidence = f"{key}: {value}"[:500]
        normalized = evidence.lower()
        if _contains_any(normalized, PROVENANCE_MARKERS):
            signals.append({"type": "c2pa_or_content_credentials", "source": "metadata", "key": key, "evidence": evidence})
        if _contains_any(normalized, SYNTHID_MARKERS):
            signals.append({"type": "synthid", "source": "metadata", "key": key, "evidence": evidence})
    return signals


def _path_like_metadata_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in {"file.name", "file.stem", "file.path", "file.relative_path", "video.format.filename"} or lowered.endswith(".filename")


def _read_content_sidecars(path: Path) -> list[tuple[Path, object]]:
    candidates = [
        path.with_suffix(path.suffix + ".c2pa.json"),
        path.with_suffix(".c2pa.json"),
        path.with_suffix(path.suffix + ".contentcredentials.json"),
        path.with_suffix(path.suffix + ".content-credentials.json"),
        path.with_suffix(path.suffix + ".provenance.json"),
        path.with_suffix(".provenance.json"),
        path.parent / f"{path.stem}.contentcredentials.json",
    ]
    payloads: list[tuple[Path, object]] = []
    for candidate in candidates:
        if not candidate.exists() or not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")[:1024 * 1024]
        except OSError:
            continue
        try:
            payload: object = json.loads(text)
        except json.JSONDecodeError:
            payload = {"text": text}
        payloads.append((candidate, payload))
    return payloads


def _verification_evidence(
    sidecar_signals: list[dict[str, object]],
    c2pa_verification: dict[str, object],
    watermark_verification: dict[str, object],
) -> list[dict[str, object]]:
    evidence = [_sidecar_evidence(signal) for signal in sidecar_signals]
    evidence.append(_verifier_evidence(c2pa_verification, default_verifier="c2patool", default_kind="c2pa_trust"))
    evidence.append(_verifier_evidence(watermark_verification, default_verifier="watermark", default_kind="provider_watermark"))
    return evidence


def _sidecar_evidence(signal: dict[str, object]) -> dict[str, object]:
    return {
        "source": "sidecar",
        "type": signal.get("type", "sidecar"),
        "path": signal.get("path", ""),
        "status": signal.get("status", "present_unverified"),
        "official_verifier_used": bool(signal.get("official_verifier_used")),
        "verifier": signal.get("verifier", ""),
        "verifier_version": signal.get("verifier_version", ""),
        "sidecar_sha256": signal.get("sidecar_sha256", ""),
        "payload_sha256": signal.get("payload_sha256", ""),
        "raw_output_sha256": signal.get("raw_output_sha256", ""),
        "command_sha256": signal.get("command_sha256", ""),
        "limitation_code": signal.get("limitation_code", "imported_sidecar_not_trust_verification"),
        "limitations": ["Sidecar payloads are imported evidence; independent trust-chain verification still requires the official verifier output."],
    }


def _verifier_evidence(result: dict[str, object], *, default_verifier: str, default_kind: str) -> dict[str, object]:
    return {
        "source": "official_verifier",
        "verifier": result.get("verifier", default_verifier),
        "kind": result.get("kind", default_kind),
        "status": result.get("status", "not_attempted"),
        "available": bool(result.get("available", False)),
        "attempted": bool(result.get("attempted", False)),
        "command": result.get("command", []),
        "command_sha256": result.get("command_sha256", ""),
        "raw_output_sha256": result.get("raw_output_sha256", ""),
        "payload_sha256": result.get("payload_sha256", ""),
        "verifier_version": result.get("verifier_version", {}),
        "provider_scope": result.get("provider_scope", ""),
        "trusted_signer_status": result.get("trusted_signer_status", ""),
        "signer": result.get("signer", ""),
        "tool_or_model": result.get("tool_or_model", ""),
        "digital_source_type": result.get("digital_source_type", ""),
        "absence_limitation": result.get("absence_limitation", ""),
        "limitation_code": result.get("limitation_code", ""),
        "reason": result.get("reason", ""),
        "verifier_profile": result.get("verifier_profile", {}),
    }


def _with_conflicting_verifier_profile(result: dict[str, object]) -> dict[str, object]:
    updated = dict(result)
    profile = object_value(updated.get("verifier_profile"))
    if not profile:
        profile = verifier_profile(
            kind=str(updated.get("kind", "")),
            status=str(updated.get("status", "")),
            availability_status=str(updated.get("availability_status", "")),
            configured=bool(updated.get("available", False) or updated.get("attempted", False)),
            requested=str(updated.get("verifier", "")),
        )
    profile["profile_kind"] = "conflicting_evidence"
    profile["conflict_policy"] = "review_needed"
    updated["verifier_profile"] = profile
    return updated


def _external_verification_release_gate(items: list[dict[str, object]], *, conflict_count: int) -> dict[str, object]:
    positive_count = sum(1 for item in items if _has_official_fixture(item, statuses={"verified"}))
    negative_count = sum(1 for item in items if _has_official_fixture(item, statuses={"missing"}))
    fixture_blockers = _external_verification_release_blockers(
        positive_count=positive_count,
        negative_count=negative_count,
        conflict_count=conflict_count,
    )
    fixture_supported = not fixture_blockers
    return {
        "version": "external-verification-release-gate-v1",
        "status": "blocked",
        "wording_mode": "external_verification_not_supported",
        "bounded_fixture_support": "sufficient" if fixture_supported else "insufficient",
        "official_positive_fixtures": positive_count,
        "official_negative_fixtures": negative_count,
        "conflicting_fixtures": conflict_count,
        "required_evidence": [
            "official verifier positive fixture with raw output hash",
            "official verifier negative fixture with raw output hash",
            "zero provenance conflicts for supported release wording",
        ],
        "fixture_blockers": fixture_blockers,
        "blockers": [
            "external-verification-supported release wording is blocked by the current W14 pilot-only claim boundary",
            *fixture_blockers,
        ],
    }


def _external_verification_release_blockers(*, positive_count: int, negative_count: int, conflict_count: int) -> list[str]:
    blockers: list[str] = []
    if positive_count < 1:
        blockers.append("missing non-conflicting official positive verifier fixture")
    if negative_count < 1:
        blockers.append("missing non-conflicting official negative verifier fixture")
    if conflict_count > 0:
        blockers.append("conflicting provenance evidence requires review")
    return blockers


def _has_official_fixture(item: dict[str, object], *, statuses: set[str]) -> bool:
    if item.get("conflict_policy") == "review_needed":
        return False
    return any(
        evidence.get("source") == "official_verifier"
        and evidence.get("status") in statuses
        and bool(evidence.get("attempted"))
        and _looks_like_sha256(str(evidence.get("raw_output_sha256", "")))
        for evidence in _list_dict_field(item, "verification_evidence")
    )


def _official_verifier_signals(c2pa_verification: dict[str, object], watermark_verification: dict[str, object]) -> list[dict[str, object]]:
    signals: list[dict[str, object]] = []
    if c2pa_verification.get("status") in {"verified", "tampered", "stripped", "present_unverified"}:
        signals.append(
            {
                "type": "c2pa_or_content_credentials",
                "source": "official_verifier",
                "status": c2pa_verification.get("status"),
                "official_verifier_used": True,
                "evidence": _safe_preview(_flatten_json(c2pa_verification)),
            }
        )
    if watermark_verification.get("status") in {"verified", "tampered", "present_unverified"}:
        signals.append(
            {
                "type": "synthid",
                "source": "official_verifier",
                "status": watermark_verification.get("status"),
                "official_verifier_used": True,
                "evidence": _safe_preview(_flatten_json(watermark_verification)),
            }
        )
    return signals


def _sidecar_signal(candidate: Path, payload: object) -> dict[str, object]:
    flattened = _flatten_json(payload)
    normalized = json.dumps(flattened, ensure_ascii=False).lower()
    verifier = str(flattened.get("verifier") or flattened.get("tool") or flattened.get("verified_by") or "")
    status = str(flattened.get("status") or flattened.get("verification_status") or "").lower()
    official_sidecar = _official_verifier_sidecar_is_valid(flattened)
    verified_value = flattened.get("verified")
    stripped = _truthy(flattened.get("stripped")) or "stripped" in status
    tampered = _truthy(flattened.get("tampered")) or _truthy(flattened.get("invalid")) or status in {"tampered", "invalid", "failed", "failure"}
    if verified_value is False:
        tampered = True
    if _contains_any(normalized, SYNTHID_MARKERS):
        signal_type = "synthid"
    elif _contains_any(normalized, PROVENANCE_MARKERS) or flattened:
        signal_type = "c2pa_or_content_credentials"
    else:
        signal_type = "sidecar"
    return {
        "type": signal_type,
        "source": "sidecar",
        "path": str(candidate),
        "status": "verified" if official_sidecar else "stripped" if stripped else "tampered" if tampered else "present_unverified",
        "official_verifier_used": official_sidecar,
        "verifier": verifier,
        "verifier_version": _sidecar_verifier_version(flattened),
        "limitation_code": "operator_supplied_official_verifier_sidecar" if official_sidecar else "imported_sidecar_not_trust_verification",
        "sidecar_sha256": _file_sha256(candidate),
        "payload_sha256": _hash_json(payload),
        "raw_output_sha256": str(flattened.get("raw_output_sha256", "")),
        "command_sha256": str(flattened.get("command_sha256", "")),
        "trusted_signer_status": str(flattened.get("trust.status") or flattened.get("trusted_signer_status") or "unknown"),
        "signer": str(flattened.get("signer") or ""),
        "evidence": _safe_preview(flattened),
    }


def _official_verifier_sidecar_is_valid(flattened: dict[str, object]) -> bool:
    verifier = str(flattened.get("verifier") or flattened.get("tool") or "").lower()
    status = str(flattened.get("status") or "").lower()
    return (
        "c2pa" in verifier
        and status == "verified"
        and _truthy(flattened.get("verified"))
        and _looks_like_sha256(str(flattened.get("raw_output_sha256") or ""))
        and _looks_like_sha256(str(flattened.get("command_sha256") or ""))
        and _looks_like_sha256(str(flattened.get("payload_sha256") or ""))
    )


def _looks_like_sha256(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdefABCDEF" for char in value)


def _content_provenance_status(sidecar_signals: list[dict[str, object]], signals: list[dict[str, object]]) -> str:
    if any(signal.get("status") == "tampered" for signal in sidecar_signals):
        return "tampered"
    if any(signal.get("status") == "stripped" for signal in sidecar_signals):
        return "stripped"
    if any(signal.get("status") == "verified" and signal.get("official_verifier_used") for signal in sidecar_signals):
        return "verified"
    if signals:
        return "present_unverified"
    return "missing"


def _provenance_type(signals: list[dict[str, object]]) -> str:
    types = {str(signal.get("type", "")) for signal in signals}
    if "synthid" in types and "c2pa_or_content_credentials" in types:
        return "c2pa_content_credentials_and_synthid"
    if "synthid" in types:
        return "synthid"
    if "c2pa_or_content_credentials" in types:
        return "c2pa_or_content_credentials"
    return "none"


def _flatten_json(payload: object, *, prefix: str = "", limit: int = 80) -> dict[str, object]:
    flattened: dict[str, object] = {}
    if isinstance(payload, dict):
        for key, value in payload.items():
            if len(flattened) >= limit:
                break
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, (dict, list)):
                flattened.update(_flatten_json(value, prefix=name, limit=limit - len(flattened)))
            else:
                flattened[name] = value
    elif isinstance(payload, list):
        for index, value in enumerate(payload[:limit]):
            flattened.update(_flatten_json(value, prefix=f"{prefix}.{index}" if prefix else str(index), limit=limit - len(flattened)))
    else:
        flattened[prefix or "value"] = payload
    return flattened


def _safe_preview(payload: dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)[:700]


def _sidecar_verifier_version(flattened: dict[str, object]) -> str:
    for key in ("verifier_version", "tool_version", "version"):
        value = flattened.get(key)
        if value:
            return str(value)
    return ""


def _file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _hash_json(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "tampered", "invalid", "stripped"}


def _contains_any(value: str, markers: tuple[str, ...] | set[str]) -> bool:
    return any(marker in value for marker in markers)


def _is_content_sidecar(path: Path) -> bool:
    return path.name.endswith((".c2pa.json", ".contentcredentials.json", ".content-credentials.json", ".provenance.json"))
