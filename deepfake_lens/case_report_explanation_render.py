from __future__ import annotations

from html import escape

from .json_types import JsonObject, object_rows, object_value, string_list


def case_explanation_markdown_lines(payload: JsonObject) -> list[str]:
    explanation = object_value(payload.get("case_explanation"))
    boundary = object_value(payload.get("claim_boundary"))
    w9 = object_value(boundary.get("w9_case_verdict"))
    lines = [
        "",
        "## Claim Boundary",
        "",
        f"- Boundary version: `{boundary.get('version', '')}`",
        f"- Claim strength: `{boundary.get('claim_strength_level', 'L0')}`",
        f"- Verdict: `{boundary.get('verdict_label', '')}`",
        f"- Sample-only lanes: {', '.join(string_list(boundary.get('sample_only_lanes'))) or 'none'}",
        f"- Unsupported lanes: {', '.join(string_list(boundary.get('unsupported_lanes'))) or 'none'}",
        f"- Why suspicious: {'; '.join(string_list(explanation.get('why_suspicious'))[:4])}",
        f"- Why not stronger: {'; '.join(string_list(explanation.get('why_not_stronger'))[:4])}",
        f"- Reason codes: {', '.join(string_list(explanation.get('reason_codes')))}",
        f"- W9 case verdict: `{w9.get('case_verdict_band', 'inconclusive')}`; capped `{w9.get('capped_claim_level', 'L0')}`; review_needed `{w9.get('review_needed', False)}`",
        f"- W9 conflicts: {', '.join(string_list(w9.get('conflicts'))) or 'none'}",
        f"- W9 why not stronger: {'; '.join(string_list(w9.get('why_not_stronger'))[:4])}",
        "",
        "### Lane Uncertainty",
        "",
    ]
    for lane in object_rows(explanation.get("lane_uncertainty")):
        sample = "sample-only" if bool(lane.get("sample_only")) else str(lane.get("status", ""))
        lines.append(f"- `{lane.get('lane', '')}`: {sample}; ceiling `{lane.get('claim_ceiling', '')}`; {lane.get('uncertainty', '')}")
    lines.extend(["", "### L0-L5 Wording Blocks", ""])
    for level, row in object_value(explanation.get("claim_strength_ladder")).items():
        allowed = "; ".join(string_list(object_value(row).get("allowed_phrases"))[:2])
        lines.append(f"- `{level}` {object_value(row).get('label_ko', '')}: {allowed}")
    return lines


def case_explanation_html(payload: JsonObject) -> str:
    explanation = object_value(payload.get("case_explanation"))
    boundary = object_value(payload.get("claim_boundary"))
    w9 = object_value(boundary.get("w9_case_verdict"))
    lanes = "".join(_lane_html(row) for row in object_rows(explanation.get("lane_uncertainty")))
    codes = escape(", ".join(string_list(explanation.get("reason_codes"))))
    why_suspicious = escape("; ".join(string_list(explanation.get("why_suspicious"))[:4]))
    why_not = escape("; ".join(string_list(explanation.get("why_not_stronger"))[:4]))
    sample_only = escape(", ".join(string_list(boundary.get("sample_only_lanes"))) or "none")
    unsupported = escape(", ".join(string_list(boundary.get("unsupported_lanes"))) or "none")
    w9_conflicts = escape(", ".join(string_list(w9.get("conflicts"))) or "none")
    w9_why_not = escape("; ".join(string_list(w9.get("why_not_stronger"))[:4]))
    ladder = "".join(_ladder_html(level, object_value(row)) for level, row in object_value(explanation.get("claim_strength_ladder")).items())
    return (
        "<section class=\"claim-boundary\">"
        "<h2>Claim Boundary</h2>"
        f"<p><strong>Claim strength:</strong> {escape(str(boundary.get('claim_strength_level', 'L0')))}</p>"
        f"<p><strong>Verdict:</strong> {escape(str(boundary.get('verdict_label', '')))}</p>"
        f"<p><strong>Sample-only lanes:</strong> {sample_only}</p>"
        f"<p><strong>Unsupported lanes:</strong> {unsupported}</p>"
        f"<p><strong>Why suspicious:</strong> {why_suspicious}</p>"
        f"<p><strong>Why not stronger:</strong> {why_not}</p>"
        f"<p><strong>Reason codes:</strong> {codes}</p>"
        f"<p><strong>W9 case verdict:</strong> {escape(str(w9.get('case_verdict_band', 'inconclusive')))}; capped "
        f"<code>{escape(str(w9.get('capped_claim_level', 'L0')))}</code>; review_needed "
        f"<code>{escape(str(w9.get('review_needed', False)))}</code></p>"
        f"<p><strong>W9 conflicts:</strong> {w9_conflicts}</p>"
        f"<p><strong>W9 why not stronger:</strong> {w9_why_not}</p>"
        f"<h3>Lane Uncertainty</h3><ul>{lanes}</ul>"
        f"<h3>L0-L5 Wording Blocks</h3><ul>{ladder}</ul>"
        "</section>"
    )


def _lane_html(row: JsonObject) -> str:
    sample = "sample-only" if bool(row.get("sample_only")) else str(row.get("status", ""))
    return (
        f"<li><code>{escape(str(row.get('lane', '')))}</code>: {escape(sample)}; "
        f"ceiling <code>{escape(str(row.get('claim_ceiling', '')))}</code>; "
        f"{escape(str(row.get('uncertainty', '')))}</li>"
    )


def _ladder_html(level: str, row: JsonObject) -> str:
    allowed = "; ".join(string_list(row.get("allowed_phrases"))[:2])
    return f"<li><code>{escape(level)}</code> {escape(str(row.get('label_ko', '')))}: {escape(allowed)}</li>"
