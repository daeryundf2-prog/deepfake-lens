from __future__ import annotations

from html import escape
from pathlib import Path

from .json_types import object_list, object_value
from .report_consistency_w10 import claim_consistency_html, claim_consistency_markdown_lines
from .report_text_safety import neutralize_forbidden_report_terms

STRICT_REDACTED_BASENAME = "[redacted-basename]"


def write_scan_evidence_markdown(
    path: Path | str,
    payload: dict[str, object],
    *,
    redact_paths: bool = False,
    strict_redaction: bool = False,
) -> None:
    scan_json = object_value(payload.get("scan_json"))
    summary = object_value(payload.get("summary"))
    policy = object_value(payload.get("source_media_policy"))
    redaction_policy = _redaction_policy(redact_paths=redact_paths, strict_redaction=strict_redaction)
    lines = [
        "# Deepfake Lens Scan Evidence Report",
        "",
        f"- Case ID: `{payload.get('case_id', '')}`",
        f"- Redaction policy: `{redaction_policy}`",
        f"- Scan JSON: `{_display_path(scan_json.get('path', ''), redact_paths=redact_paths, strict_redaction=strict_redaction)}`",
        f"- Scan sha256: `{scan_json.get('sha256', '')}`",
        f"- Total files: `{summary.get('total', summary.get('total_files', 'unknown'))}`",
        f"- Source media mode: `{policy.get('mode', '')}`",
        "",
        "## Evidence Basis",
        "",
        "- This report packages an existing scan JSON and records its sha256.",
        "- Source media is not copied unless `--include-original-media` is explicitly used.",
        "- Pixel/model claims remain bounded by the scan and any separate benchmark/readiness artifacts.",
        "",
        "## Threshold and calibration",
        "",
        "- Threshold source: `scan_json_package_only`",
        "- Calibration status: held-out calibration is not attached to this packaged scan report.",
        "- Held-out status: `not_attached`",
        "",
        "## Provenance",
        "",
        f"- Status: `{_scan_provenance_status(payload)}`",
        "- Verified provenance is reported only when the packaged scan row already contains verifier-backed provenance.",
        "- Missing provenance is inconclusive and does not prove human origin.",
        "",
        "## What this does not prove",
        "",
        "- This is not legal proof or final forensic truth.",
        "- This does not identify a specific source or provider unless a separate source claim policy allows it.",
        "- This does not prove clean origin when no suspicious signal is observed.",
        "",
        "## File Evidence",
        "",
        "| Path | Status |",
        "| --- | --- |",
    ]
    scan = object_value(payload.get("scan"))
    for item in object_list(scan.get("items")):
        row = object_value(item)
        display_path = _display_path(row.get("path", ""), redact_paths=redact_paths, strict_redaction=strict_redaction)
        lines.append(f"| `{display_path}` | `{row.get('status', '')}` |")
    lines.extend(claim_consistency_markdown_lines(payload))
    lines.extend(
        [
            "",
            "## Reproduce",
            "",
            "```sh",
            _reproduce_command(scan_json, redact_paths=redact_paths or strict_redaction),
            "```",
        ]
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(neutralize_forbidden_report_terms("\n".join(lines) + "\n"), encoding="utf-8")


def write_scan_evidence_html(
    path: Path | str,
    payload: dict[str, object],
    *,
    redact_paths: bool = False,
    strict_redaction: bool = False,
) -> None:
    scan_json = object_value(payload.get("scan_json"))
    summary = object_value(payload.get("summary"))
    policy = object_value(payload.get("source_media_policy"))
    scan = object_value(payload.get("scan"))
    rows = []
    for item in object_list(scan.get("items")):
        row = object_value(item)
        display_path = _display_path(row.get("path", ""), redact_paths=redact_paths, strict_redaction=strict_redaction)
        rows.append(f"<tr><td>{escape(display_path)}</td><td>{escape(str(row.get('status', '')))}</td></tr>")
    redaction_policy = _redaction_policy(redact_paths=redact_paths, strict_redaction=strict_redaction)
    html_lines = [
        "<!doctype html>",
        '<html lang="en">',
        '<head><meta charset="utf-8"><title>Deepfake Lens Scan Evidence Report</title></head>',
        "<body>",
        "<h1>Deepfake Lens Scan Evidence Report</h1>",
        "<ul>",
        f"  <li>Case ID: <code>{escape(str(payload.get('case_id', '')))}</code></li>",
        f"  <li>Redaction policy: <code>{escape(redaction_policy)}</code></li>",
        f"  <li>Scan JSON: <code>{escape(_display_path(scan_json.get('path', ''), redact_paths=redact_paths, strict_redaction=strict_redaction))}</code></li>",
        f"  <li>Scan sha256: <code>{escape(str(scan_json.get('sha256', '')))}</code></li>",
        f"  <li>Total files: <code>{escape(str(summary.get('total', summary.get('total_files', 'unknown'))))}</code></li>",
        f"  <li>Source media mode: <code>{escape(str(policy.get('mode', '')))}</code></li>",
        "</ul>",
        "<h2>Evidence Basis</h2>",
        "<p>This report packages an existing scan JSON, records its sha256, and does not copy source media unless explicitly requested.</p>",
        "<h2>Threshold and calibration</h2>",
        "<p><strong>Threshold source:</strong> <code>scan_json_package_only</code></p>",
        "<p><strong>Calibration status:</strong> held-out calibration is not attached to this packaged scan report.</p>",
        "<p><strong>Held-out status:</strong> <code>not_attached</code></p>",
        "<h2>Provenance</h2>",
        f"<p><strong>Status:</strong> <code>{escape(_scan_provenance_status(payload))}</code></p>",
        "<p>Verified provenance is reported only when the packaged scan row already contains verifier-backed provenance.</p>",
        "<p>Missing provenance is inconclusive and does not prove human origin.</p>",
        "<h2>What this does not prove</h2>",
        "<ul>"
        "<li>This is not legal proof or final forensic truth.</li>"
        "<li>This does not identify a specific source or provider unless a separate source claim policy allows it.</li>"
        "<li>This does not prove clean origin when no suspicious signal is observed.</li>"
        "</ul>",
        "<h2>File Evidence</h2>",
        f"<table><thead><tr><th>Path</th><th>Status</th></tr></thead><tbody>{''.join(rows)}</tbody></table>",
        claim_consistency_html(payload),
        "<h2>Reproduce</h2>",
        f"<pre>{escape(_reproduce_command(scan_json, redact_paths=redact_paths or strict_redaction))}</pre>",
        "</body>",
        "</html>",
    ]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(neutralize_forbidden_report_terms("\n".join(html_lines) + "\n"), encoding="utf-8")


def _redaction_policy(*, redact_paths: bool, strict_redaction: bool) -> str:
    if strict_redaction:
        return "strict_path_and_basename"
    if redact_paths:
        return "path_only"
    return "none"


def _display_path(value: object, *, redact_paths: bool, strict_redaction: bool) -> str:
    path = str(value)
    if strict_redaction:
        return STRICT_REDACTED_BASENAME if path else ""
    if not redact_paths:
        return path
    return Path(path).name if path else ""


def _reproduce_command(scan_json: dict[str, object], *, redact_paths: bool) -> str:
    if redact_paths:
        return "# reproduce command omitted from redacted human report; inspect local JSON on the analysis machine"
    return f"python -m deepfake_lens report --scan-json {scan_json.get('path', '')} --out case-report.json --redact-paths --no-extract-videos"


def _scan_provenance_status(payload: dict[str, object]) -> str:
    scan = object_value(payload.get("scan"))
    observed = []
    for item in object_list(scan.get("items")):
        row = object_value(item)
        result = object_value(row.get("result"))
        provenance = object_value(result.get("content_provenance"))
        status = str(provenance.get("status", "")).strip()
        if status:
            observed.append(status)
    if "verified" in observed:
        return "verified_provenance_observed"
    if observed:
        return "present_or_inconclusive"
    return "not_attached"
