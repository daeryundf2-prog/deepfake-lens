from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path

from .core import BatchScanSummary, ScanItem


def write_html_report(path: Path | str, summary: BatchScanSummary, items: list[ScanItem], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(_html_row(item, redact_paths=redact_paths) for item in items)
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Report</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    .note {{ color: #5f6b7a; }}
    img.heatmap {{ width: 96px; height: 96px; object-fit: cover; image-rendering: pixelated; border: 1px solid #d8dee9; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Report</h1>
  <p>Scanned {summary.total} files: high={summary.high}, medium={summary.medium}, unknown={summary.unknown}, low={summary.low}, unsupported/failed={summary.unsupported_or_failed}, duplicates={summary.duplicates}, skipped={summary.skipped}, cached={summary.cached}</p>
  <p class="note">Local-only screening report. Scores are prioritization evidence, not final truth labels.</p>
  <table>
    <thead><tr><th>risk</th><th>score</th><th>pixel</th><th>source</th><th>source evidence</th><th>forensics</th><th>file</th><th>heatmap</th><th>top signal</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(body, encoding="utf-8")


def write_pdf_report(path: Path | str, summary: BatchScanSummary, items: list[ScanItem], *, redact_paths: bool = False) -> None:
    lines = [
        "Deepfake Lens Report",
        f"Scanned {summary.total} files: high={summary.high}, medium={summary.medium}, unknown={summary.unknown}, low={summary.low}, unsupported/failed={summary.unsupported_or_failed}, duplicates={summary.duplicates}, skipped={summary.skipped}, cached={summary.cached}",
        "Local-only screening report. Scores are prioritization evidence, not final truth labels.",
        "",
    ]
    for item in items[:80]:
        result = item.result
        score = result.score if result else "-"
        risk = result.band_label if result else item.status
        source = result.source_attribution_label or result.source_guess.label if result else "-"
        if result and result.model_analysis and result.model_analysis.source_unknown_reason:
            source = f"{source} ({result.model_analysis.source_unknown_reason})"
        top_signal = result.signals[0].title if result and result.signals else (item.error or "")
        lines.append(f"{risk} {score} {_display_path(item.path, redact_paths=redact_paths)} {source} {top_signal}")
    _write_minimal_pdf(Path(path), lines)


def write_eval_html_report(path: Path | str, payload: dict[str, object], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    metrics = _object_map(payload.get("metrics"))
    claim_strength = _object_map(payload.get("claim_strength"))
    confusion = _object_map(payload.get("confusion"))
    case_summary = _object_map(payload.get("case_summary"))
    false_positives = _object_list(case_summary.get("false_positives"))
    false_negatives = _object_list(case_summary.get("false_negatives"))
    rows = "\n".join(_eval_row(row, redact_paths=redact_paths) for row in _dict_rows(payload.get("items")))
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Benchmark</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
    .metric {{ border: 1px solid #d8dee9; padding: 10px; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Benchmark</h1>
  <p><strong>Claim strength:</strong> {escape(str(claim_strength.get("level", "L0")))} {escape(str(claim_strength.get("label_ko", "")))}</p>
  <div class="grid">
    <div class="metric">accuracy<br><strong>{escape(str(metrics.get("accuracy", "-")))}</strong></div>
    <div class="metric">precision<br><strong>{escape(str(metrics.get("precision", "-")))}</strong></div>
    <div class="metric">recall<br><strong>{escape(str(metrics.get("recall", "-")))}</strong></div>
    <div class="metric">AUROC<br><strong>{escape(str(metrics.get("auroc", "-")))}</strong></div>
    <div class="metric">FP/FN<br><strong>{len(false_positives)} / {len(false_negatives)}</strong></div>
  </div>
  <p>Confusion: {escape(str(confusion))}</p>
  <table>
    <thead><tr><th>label</th><th>predicted</th><th>score</th><th>source</th><th>guess</th><th>file</th><th>heatmap</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(body, encoding="utf-8")


def write_case_review_html(path: Path | str, payload: dict[str, object], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    case_summary = _object_map(payload.get("case_summary"))
    false_positives = _object_list(case_summary.get("false_positives"))
    false_negatives = _object_list(case_summary.get("false_negatives"))
    rows = []
    for case_type, cases in (("false_positive", false_positives), ("false_negative", false_negatives)):
        for row in cases:
            if isinstance(row, dict):
                rows.append(_case_row(case_type, row, redact_paths=redact_paths))
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Case Review</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    .fp {{ color: #9f2d20; }}
    .fn {{ color: #755800; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Case Review</h1>
    <p>False positives: {len(false_positives)} / False negatives: {len(false_negatives)}</p>
  <table>
    <thead><tr><th>case</th><th>label</th><th>predicted</th><th>score</th><th>source</th><th>guess</th><th>file</th><th>heatmap</th><th>review</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(body, encoding="utf-8")


def write_heatmap_overlay_html(path: Path | str, payload: dict[str, object], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for row in _dict_rows(payload.get("items")):
        if not row.get("heatmap_path"):
            continue
        tiles = row.get("tile_map", [])
        tile_text = json.dumps(tiles[:6], ensure_ascii=False) if isinstance(tiles, list) else ""
        rows.append(
            "<tr>"
            f"<td>{escape(str(row.get('label', '')))}</td>"
            f"<td>{escape(str(row.get('predicted', '')))}</td>"
            f"<td>{escape(str(row.get('score', '')))}</td>"
            f"<td>{escape(_display_path(str(row.get('path', '')), redact_paths=redact_paths))}</td>"
            f"<td>{_heatmap_img(str(row.get('heatmap_path') or '') or None)}</td>"
            f"<td><pre>{escape(tile_text)}</pre></td>"
            "</tr>"
        )
    html = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Heatmap Overlay</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    img.heatmap {{ width: 160px; height: 160px; object-fit: cover; image-rendering: pixelated; border: 1px solid #d8dee9; }}
    pre {{ margin: 0; white-space: pre-wrap; }}
  </style>
</head>
<body>
  <h1>Heatmap Overlay Review</h1>
  <table>
    <thead><tr><th>label</th><th>predicted</th><th>score</th><th>file</th><th>heatmap</th><th>top tiles</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(html, encoding="utf-8")


def write_case_review_jsonl(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    case_summary = _object_map(payload.get("case_summary"))
    case_rows: list[tuple[str, list[object]]] = [
        ("false_positive", _object_list(case_summary.get("false_positives"))),
        ("false_negative", _object_list(case_summary.get("false_negatives"))),
    ]
    with output.open("w", encoding="utf-8") as handle:
        for case_type, rows in case_rows:
            for row in rows:
                if not isinstance(row, dict):
                    continue
                handle.write(
                    json.dumps(
                        {
                            "case": case_type,
                            "status": "unreviewed",
                            "note": "",
                            **row,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )


def _html_row(item: ScanItem, *, redact_paths: bool) -> str:
    result = item.result
    risk = result.band_label if result else item.status
    score = str(result.score) if result else "-"
    pixel = "-"
    source = "-"
    source_evidence = "-"
    forensic_evidence = "-"
    signal = item.error or ""
    heatmap = ""
    if result:
        if result.pixel_analysis and result.pixel_analysis.available:
            pixel = str(result.pixel_analysis.score)
            heatmap = _heatmap_img(result.pixel_analysis.heatmap_path)
        source = result.source_attribution_label or result.source_guess.label
        source_evidence = _source_evidence_text(result)
        forensic_evidence = _forensic_evidence_text(result)
        signal = result.signals[0].detail if result.signals else "강한 의심 신호 없음"
    return (
        "<tr>"
        f"<td>{escape(risk)}</td>"
        f"<td>{escape(score)}</td>"
        f"<td>{escape(pixel)}</td>"
        f"<td>{escape(source)}</td>"
        f"<td>{escape(source_evidence)}</td>"
        f"<td>{escape(forensic_evidence)}</td>"
        f"<td>{escape(_display_path(item.path, redact_paths=redact_paths))}</td>"
        f"<td>{heatmap}</td>"
        f"<td>{escape(signal)}</td>"
        "</tr>"
    )


def _object_map(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _object_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return value


def _dict_rows(value: object) -> list[dict[str, object]]:
    return [_object_map(row) for row in _object_list(value) if isinstance(row, dict)]


def _source_evidence_text(result) -> str:
    model = result.model_analysis
    if not model:
        return "metadata/text evidence only"
    if model.source_unknown_reason:
        return model.source_unknown_reason
    matches = model.source_top_matches[:3]
    if matches:
        return "; ".join(
            f"{match.get('source', '')}:{match.get('probability', match.get('similarity', ''))}"
            for match in matches
        )
    if model.source_confidence is not None:
        return f"source_confidence={model.source_confidence:.3f}"
    return model.detail


def _forensic_evidence_text(result) -> str:
    panel = result.evidence_panel if isinstance(result.evidence_panel, dict) else {}
    timeline = result.timeline_consistency if isinstance(result.timeline_consistency, dict) else {}
    software = result.software_traces if isinstance(result.software_traces, dict) else {}
    integrity = result.file_integrity if isinstance(result.file_integrity, dict) else {}
    parts = []
    if panel:
        parts.append(f"panel={panel.get('overall', 'unknown')}")
    if timeline:
        parts.append(f"timeline={timeline.get('status', 'unknown')}")
    if software:
        parts.append(f"software_traces={software.get('trace_count', 0)}")
    if integrity.get("sha256"):
        parts.append(f"sha256={str(integrity.get('sha256'))[:12]}")
    return "; ".join(parts) if parts else "no forensic context"


def _eval_row(row: dict[str, object], *, redact_paths: bool) -> str:
    return (
        "<tr>"
        f"<td>{escape(str(row.get('label', '')))}</td>"
        f"<td>{escape(str(row.get('predicted', '')))}</td>"
        f"<td>{escape(str(row.get('score', '')))}</td>"
        f"<td>{escape(str(row.get('source', '')))}</td>"
        f"<td>{escape(str(row.get('source_guess', '')))}</td>"
        f"<td>{escape(_display_path(str(row.get('path', '')), redact_paths=redact_paths))}</td>"
        f"<td>{_heatmap_img(str(row.get('heatmap_path') or '') or None)}</td>"
        "</tr>"
    )


def _case_row(case_type: str, row: dict[str, object], *, redact_paths: bool) -> str:
    css_class = "fp" if case_type == "false_positive" else "fn"
    return (
        f'<tr class="{css_class}">'
        f"<td>{escape(case_type)}</td>"
        f"<td>{escape(str(row.get('label', '')))}</td>"
        f"<td>{escape(str(row.get('predicted', '')))}</td>"
        f"<td>{escape(str(row.get('score', '')))}</td>"
        f"<td>{escape(str(row.get('source', '')))}</td>"
        f"<td>{escape(str(row.get('source_guess', '')))}</td>"
        f"<td>{escape(_display_path(str(row.get('path', '')), redact_paths=redact_paths))}</td>"
        f"<td>{_heatmap_img(str(row.get('heatmap_path') or '') or None)}</td>"
        "<td><select><option>unreviewed</option><option>label issue</option><option>threshold issue</option><option>model miss</option><option>data leakage</option></select><br><textarea rows=\"2\" cols=\"28\" placeholder=\"local review note\"></textarea></td>"
        "</tr>"
    )


def _display_path(path: str, *, redact_paths: bool) -> str:
    return Path(path).name if redact_paths else path


def _heatmap_img(path: str | None) -> str:
    if not path:
        return ""
    heatmap = Path(path)
    try:
        if heatmap.suffix.lower() != ".png" or heatmap.stat().st_size > 512 * 1024:
            return escape(heatmap.name)
        encoded = base64.b64encode(heatmap.read_bytes()).decode("ascii")
    except OSError:
        return escape(heatmap.name)
    return f'<img class="heatmap" alt="heatmap" src="data:image/png;base64,{encoded}">'


def _write_minimal_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content_lines = ["BT", "/F1 11 Tf", "50 780 Td"]
    for index, line in enumerate(lines):
        if index:
            content_lines.append("0 -15 Td")
        content_lines.append(f"({_pdf_escape(line[:110])}) Tj")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1", errors="replace")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >> stream\n" + stream + b"\nendstream endobj\n",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(output))
        output.extend(obj)
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    path.write_bytes(bytes(output))


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
