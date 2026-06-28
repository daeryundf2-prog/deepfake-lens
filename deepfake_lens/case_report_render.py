from __future__ import annotations

import json
from html import escape
from pathlib import Path

from .case_report_core_values import STRICT_REDACTED_BASENAME, _dict_value, _list_value, _string_list, _write_json
from .case_report_evidence_basis import evidence_basis_html, evidence_basis_markdown_lines
from .case_report_explanation_render import case_explanation_html, case_explanation_markdown_lines
from .case_report_honesty import claim_honesty_html, claim_honesty_markdown_lines
from .report_consistency_w10 import attach_claim_consistency, claim_consistency_html, claim_consistency_markdown_lines
from .report_text_safety import neutralize_forbidden_report_terms

def write_case_report_json(path: Path | str, payload: dict[str, object]) -> None:
    attach_claim_consistency(payload)
    _write_json(Path(path), payload)

def write_case_report_markdown(path: Path | str, payload: dict[str, object]) -> None:
    attach_claim_consistency(payload)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    target = _dict_value(payload.get("target"))
    verdict = _dict_value(payload.get("verdict"))
    repro = _dict_value(payload.get("reproducibility"))
    hashes = _dict_value(repro.get("hashes"))
    why_not_stronger = _string_list(verdict.get("why_not_stronger"))[:6]
    evidence_basis = _dict_value(payload.get("evidence_basis")) or _dict_value(verdict.get("evidence_basis"))
    file_evidence = _file_evidence_rows(payload)
    redact_paths = bool(payload.get("redact_paths"))
    strict_redaction = bool(payload.get("strict_redaction"))
    reproduce_commands = _reproduce_commands(payload, redact_paths=redact_paths or strict_redaction)
    lines = [
        "# Deepfake Lens Evidence Report",
        "",
        f"- Case id: `{payload.get('case_id', '')}`",
        f"- Redaction policy: `{payload.get('redaction_policy', 'none')}`",
        f"- Verdict: **{verdict.get('label', 'inconclusive')}**",
        f"- Confidence: `{verdict.get('confidence', 'unknown')}`",
        f"- Score: `{verdict.get('score', 0)}`",
        f"- Claim level: `{verdict.get('claim_level', 'none')}`",
        f"- Claim strength: `{verdict.get('claim_strength_level', 'L0')}` {verdict.get('claim_strength_label', '')}",
        f"- Why not stronger: {'; '.join(why_not_stronger)}",
        f"- Target: `{target.get('display_path', target.get('path', ''))}`",
        f"- SHA-256: `{target.get('sha256', '')}`",
        f"- Size: `{target.get('size_bytes', 0)}` bytes",
        f"- MIME: `{target.get('mime_type', '')}`",
        f"- Config hash: `{hashes.get('config_hash', '')}`",
        "",
        "## Evidence",
        "",
    ]
    for card in _list_value(payload.get("evidence_cards")):
        if isinstance(card, dict):
            lines.extend(
                [
                    f"### {card.get('title', '')}",
                    "",
                    f"- Category: `{card.get('category', '')}`",
                    f"- Strength: `{card.get('strength', '')}`",
                    f"- Supports: `{card.get('supports', '')}`",
                    f"- Detail: {card.get('detail', '')}",
                    "",
                ]
    )
    lines.extend(["## Evidence Basis", ""])
    if evidence_basis:
        for key, value in evidence_basis.items():
            redacted_value = _redacted_evidence_basis_value(
                str(key),
                value,
                redact_paths=redact_paths,
                strict_redaction=strict_redaction,
            )
            lines.append(f"- {key}: `{_inline_json(redacted_value)}`")
    else:
        lines.append("- No evidence basis was available.")
    lines.extend(claim_honesty_markdown_lines(payload))
    lines.extend(claim_consistency_markdown_lines(payload))
    lines.extend(case_explanation_markdown_lines(payload))
    lines.extend(evidence_basis_markdown_lines(payload))
    lines.extend(["", "## File Evidence", ""])
    for row in file_evidence:
        threshold_basis = _dict_value(row.get("threshold_basis"))
        evidence_classes = ", ".join(_string_list(row.get("evidence_classes")))
        lines.extend(
            [
                f"### {_display_text(row)}",
                "",
                f"- SHA-256: `{row.get('sha256', '')}`",
                f"- Evidence classes: `{evidence_classes}`",
                f"- Claim level: `{row.get('claim_level', '')}`",
                f"- Model/profile: `{row.get('model_profile_version', '')}`",
                f"- threshold_source: `{threshold_basis.get('source', '')}`",
                f"- Threshold: `{threshold_basis.get('threshold', '')}`",
                "",
            ]
        )
    lines.extend(["## Reproduce", ""])
    if reproduce_commands:
        for command in reproduce_commands:
            lines.extend(["```sh", command, "```", ""])
    else:
        lines.append("- No reproduce command was recorded.")
    lines.extend(["## Limitations", ""])
    for item in _list_value(payload.get("limitations")):
        lines.append(f"- {item}")
    lines.extend(["", "## Next Checks", ""])
    for item in _list_value(payload.get("next_checks")):
        lines.append(f"- {item}")
    output.write_text(neutralize_forbidden_report_terms("\n".join(lines).rstrip() + "\n"), encoding="utf-8")

def write_case_report_html(path: Path | str, payload: dict[str, object]) -> None:
    attach_claim_consistency(payload)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    target = _dict_value(payload.get("target"))
    verdict = _dict_value(payload.get("verdict"))
    cards = "\n".join(_html_card(card) for card in _list_value(payload.get("evidence_cards")) if isinstance(card, dict))
    evidence_basis = _dict_value(payload.get("evidence_basis")) or _dict_value(verdict.get("evidence_basis"))
    file_rows = "\n".join(_html_file_evidence_row(row) for row in _file_evidence_rows(payload))
    redact_paths = bool(payload.get("redact_paths"))
    strict_redaction = bool(payload.get("strict_redaction"))
    evidence_basis_rows = "\n".join(
        f"<tr><th>{escape(str(key))}</th><td><code>{escape(_inline_json(_redacted_evidence_basis_value(str(key), value, redact_paths=redact_paths, strict_redaction=strict_redaction)))}</code></td></tr>"
        for key, value in evidence_basis.items()
    )
    reproduce_commands = "".join(
        f"<pre><code>{escape(command)}</code></pre>" for command in _reproduce_commands(payload, redact_paths=redact_paths or strict_redaction)
    )
    limitations = "".join(f"<li>{escape(str(item))}</li>" for item in _list_value(payload.get("limitations")))
    next_checks = "".join(f"<li>{escape(str(item))}</li>" for item in _list_value(payload.get("next_checks")))
    claim_strength = _dict_value(payload.get("claim_strength"))
    blockers = _string_list(claim_strength.get("blockers"))
    honesty_html = claim_honesty_html(payload)
    consistency_html = claim_consistency_html(payload)
    explanation_html = case_explanation_html(payload)
    evidence_summary_html = evidence_basis_html(payload)
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Evidence Report</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    .summary {{ border: 1px solid #d8dee9; padding: 16px; margin-bottom: 20px; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }}
    .card {{ border: 1px solid #d8dee9; padding: 12px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    code {{ overflow-wrap: anywhere; }}
    pre {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Evidence Report</h1>
  <section class="summary">
    <p><strong>Verdict:</strong> {escape(str(verdict.get('label', 'inconclusive')))} ({escape(str(verdict.get('confidence', 'unknown')))})</p>
    <p><strong>Redaction policy:</strong> <code>{escape(str(payload.get('redaction_policy', 'none')))}</code></p>
    <p><strong>Score:</strong> {escape(str(verdict.get('score', 0)))} / <strong>Claim:</strong> {escape(str(verdict.get('claim_level', 'none')))}</p>
    <p><strong>Claim strength:</strong> {escape(str(claim_strength.get('level', 'L0')))} {escape(str(claim_strength.get('label_ko', '')))}</p>
    <p><strong>Why not stronger:</strong> {escape('; '.join(str(item) for item in blockers[:6]))}</p>
    <p><strong>Target:</strong> <code>{escape(str(target.get('display_path', target.get('path', ''))))}</code></p>
    <p><strong>SHA-256:</strong> <code>{escape(str(target.get('sha256', '')))}</code></p>
  </section>
  {honesty_html}
  {consistency_html}
  {explanation_html}
  {evidence_summary_html}
  <h2>Evidence</h2>
  <section class="cards">{cards}</section>
  <h2>Evidence Basis</h2>
  <table>{evidence_basis_rows or '<tr><td>No evidence basis was available.</td></tr>'}</table>
  <h2>File Evidence</h2>
  <table>
    <thead><tr><th>file</th><th>sha256</th><th>evidence classes</th><th>claim</th><th>threshold_source</th><th>model/profile</th></tr></thead>
    <tbody>{file_rows}</tbody>
  </table>
  <h2>Reproduce</h2>
  {reproduce_commands or '<p>No reproduce command was recorded.</p>'}
  <h2>Limitations</h2>
  <ul>{limitations}</ul>
  <h2>Next Checks</h2>
  <ul>{next_checks}</ul>
</body>
</html>
"""
    output.write_text(neutralize_forbidden_report_terms(body), encoding="utf-8")

def _file_evidence_rows(payload: dict[str, object]) -> list[dict[str, object]]:
    rows = []
    for value in _list_value(payload.get("file_evidence")):
        if isinstance(value, dict):
            rows.append(_dict_value(value))
    return rows

def _reproduce_commands(payload: dict[str, object], *, redact_paths: bool = False) -> list[str]:
    if redact_paths:
        return ["# reproduce command omitted from redacted human report; inspect local JSON on the analysis machine"]
    seen = set()
    commands = []
    for row in _file_evidence_rows(payload):
        command = str(row.get("reproduce_command", "")).strip()
        if command and command not in seen:
            seen.add(command)
            commands.append(command)
    return commands

def _inline_json(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)) or value is None:
        return str(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)

def _redacted_evidence_basis_value(key: str, value: object, *, redact_paths: bool, strict_redaction: bool) -> object:
    if not redact_paths and not strict_redaction:
        return value
    if key.endswith("_path") or key == "dataset":
        text = str(value)
        if strict_redaction:
            return STRICT_REDACTED_BASENAME if text else ""
        return Path(text).name if text else ""
    return value

def _display_text(row: dict[str, object]) -> str:
    for key in ("display_path", "path", "media_kind"):
        value = str(row.get(key, "")).strip()
        if value:
            return value
    return "file"

def _html_file_evidence_row(row: dict[str, object]) -> str:
    threshold_basis = _dict_value(row.get("threshold_basis"))
    evidence_classes = ", ".join(_string_list(row.get("evidence_classes")))
    return (
        "<tr>"
        f"<td><code>{escape(_display_text(row))}</code></td>"
        f"<td><code>{escape(str(row.get('sha256', '')))}</code></td>"
        f"<td>{escape(evidence_classes)}</td>"
        f"<td>{escape(str(row.get('claim_level', '')))}</td>"
        f"<td>{escape(str(threshold_basis.get('source', '')))}</td>"
        f"<td>{escape(str(row.get('model_profile_version', '')))}</td>"
        "</tr>"
    )

def _html_card(card: dict[str, object]) -> str:
    return (
        '<article class="card">'
        f"<h3>{escape(str(card.get('title', '')))}</h3>"
        f"<p><strong>{escape(str(card.get('strength', '')))}</strong> / {escape(str(card.get('supports', '')))}</p>"
        f"<p>{escape(str(card.get('detail', '')))}</p>"
        f"<p><code>{escape(str(card.get('raw_reference', '')))}</code></p>"
        "</article>"
    )
