from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Any

from .datasets import DATASET_MANIFEST_VERSION, GROUND_TRUTH_SCHEMA_VERSION, is_negative_label, is_positive_label


REVIEW_FEEDBACK_VERSION = "review-feedback-v1"
TRAINING_STATUSES = {"confirmed_model_error", "threshold_issue", "model_miss", "label_issue", "confirmed_ai", "confirmed_real"}
EXCLUDED_STATUSES = {"data_leakage", "exclude"}


def build_review_feedback(path: Path | str, *, root: Path | str | None = None) -> dict[str, Any]:
    review_path = Path(path)
    root_path = Path(root) if root else review_path.parent
    raw_rows = _read_jsonl(review_path)
    items = [_review_item(row, root=root_path) for row in raw_rows]
    reviewed = [item for item in items if item["status"] != "unreviewed"]
    training_items = [item for item in items if item["use_for_training"]]
    return {
        "version": REVIEW_FEEDBACK_VERSION,
        "source": str(review_path),
        "root": str(root_path),
        "summary": {
            "total": len(items),
            "reviewed": len(reviewed),
            "unreviewed": len(items) - len(reviewed),
            "training_rows": len(training_items),
            "label_corrections": sum(1 for item in items if item["action"] == "correct_label"),
            "hard_cases": sum(1 for item in items if item["action"] == "add_hard_case"),
            "threshold_cases": sum(1 for item in items if item["action"] == "recalibrate_threshold"),
            "excluded": sum(1 for item in items if item["status"] in EXCLUDED_STATUSES),
        },
        "by_status": _count_by(items, "status"),
        "by_case": _count_by(items, "case"),
        "by_action": _count_by(items, "action"),
        "items": items,
    }


def write_review_feedback(path: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_review_manifest(review_path: Path | str, *, root: Path | str | None = None, split: str = "review") -> dict[str, Any]:
    feedback = build_review_feedback(review_path, root=root)
    records = [_manifest_record(item, split=split) for item in feedback["items"] if isinstance(item, dict) and item.get("use_for_training")]
    return {
        "version": DATASET_MANIFEST_VERSION,
        "schema_version": GROUND_TRUTH_SCHEMA_VERSION,
        "summary": _manifest_summary(str(feedback["root"]), records),
        "records": records,
        "review": {
            "version": "review-training-manifest-v1",
            "source": feedback["source"],
            "accepted_records": len(records),
            "excluded_records": int(feedback["summary"]["excluded"]) if isinstance(feedback.get("summary"), dict) else 0,
        },
    }


def write_review_manifest(path: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_review_csv(path: Path | str, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["path", "case", "status", "action", "label", "review_label", "predicted", "score", "source", "note", "use_for_training"]
    rows = [item for item in payload.get("items", []) if isinstance(item, dict)]
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_review_html(path: Path | str, payload: dict[str, Any], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = payload.get("summary", {}) if isinstance(payload.get("summary"), dict) else {}
    rows = "\n".join(_html_row(item, redact_paths=redact_paths) for item in payload.get("items", []) if isinstance(item, dict))
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Review Feedback</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    .train {{ color: #0f766e; font-weight: 700; }}
    .exclude {{ color: #b42318; font-weight: 700; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Review Feedback</h1>
  <p>reviewed={escape(str(summary.get("reviewed", 0)))}, training={escape(str(summary.get("training_rows", 0)))}, corrections={escape(str(summary.get("label_corrections", 0)))}, excluded={escape(str(summary.get("excluded", 0)))}</p>
  <table>
    <thead><tr><th>status</th><th>action</th><th>label</th><th>review label</th><th>predicted</th><th>score</th><th>source</th><th>file</th><th>note</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(body, encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _review_item(row: dict[str, Any], *, root: Path) -> dict[str, Any]:
    status = _normalize_status(row.get("status"))
    original_label = _normalize_label(row.get("label"))
    predicted = _normalize_label(row.get("predicted"))
    review_label = _review_label(row, status=status, original_label=original_label, predicted=predicted)
    action = _action(status=status, original_label=original_label, review_label=review_label)
    path = str(row.get("path", ""))
    return {
        "path": path,
        "resolved_path": str((root / path).resolve()) if path and not Path(path).is_absolute() else path,
        "case": str(row.get("case", "unspecified") or "unspecified"),
        "status": status,
        "action": action,
        "label": original_label,
        "review_label": review_label,
        "predicted": predicted,
        "score": _optional_int(row.get("score")),
        "source": str(row.get("source", "") or row.get("source_guess", "") or "review"),
        "source_guess": str(row.get("source_guess", "") or ""),
        "note": str(row.get("note", "") or row.get("review_note", "") or ""),
        "use_for_training": status in TRAINING_STATUSES and _is_training_label(review_label) and status not in EXCLUDED_STATUSES,
    }


def _normalize_status(value: object) -> str:
    text = str(value or "unreviewed").strip().lower().replace("-", " ").replace("_", " ")
    aliases = {
        "": "unreviewed",
        "unreviewed": "unreviewed",
        "confirmed": "confirmed_model_error",
        "confirmed model error": "confirmed_model_error",
        "model error": "confirmed_model_error",
        "threshold issue": "threshold_issue",
        "model miss": "model_miss",
        "label issue": "label_issue",
        "label correction": "label_issue",
        "data leakage": "data_leakage",
        "leakage": "data_leakage",
        "exclude": "exclude",
        "excluded": "exclude",
        "confirmed ai": "confirmed_ai",
        "ai": "confirmed_ai",
        "confirmed real": "confirmed_real",
        "real": "confirmed_real",
    }
    return aliases.get(text, text.replace(" ", "_"))


def _normalize_label(value: object) -> str:
    text = str(value or "unknown").strip().lower().replace("-", "_")
    if text in {"fake", "synthetic", "generated", "deepfake"}:
        return "ai"
    if text in {"human", "camera", "authentic", "original"}:
        return "real"
    if text in {"edited", "ai", "real"}:
        return text
    return "unknown"


def _review_label(row: dict[str, Any], *, status: str, original_label: str, predicted: str) -> str:
    explicit = _normalize_label(row.get("review_label") or row.get("corrected_label") or row.get("final_label"))
    if explicit != "unknown":
        return explicit
    if status == "confirmed_ai":
        return "ai"
    if status == "confirmed_real":
        return "real"
    if status == "label_issue" and predicted != "unknown":
        return predicted
    return original_label


def _action(*, status: str, original_label: str, review_label: str) -> str:
    if status == "unreviewed":
        return "needs_review"
    if status in EXCLUDED_STATUSES:
        return "exclude_from_training"
    if _is_training_label(review_label) and review_label != original_label:
        return "correct_label"
    if status == "threshold_issue":
        return "recalibrate_threshold"
    if status in {"model_miss", "confirmed_model_error", "confirmed_ai", "confirmed_real"}:
        return "add_hard_case"
    return "keep_review_note"


def _manifest_record(item: dict[str, Any], *, split: str) -> dict[str, Any]:
    return {
        "path": item.get("path", ""),
        "label": item.get("review_label", "unknown"),
        "split": split,
        "source": item.get("source", "review"),
        "mask_path": "",
        "generator": item.get("source", ""),
        "license": "",
        "width": None,
        "height": None,
        "size_bytes": None,
        "review_status": item.get("status", ""),
        "review_action": item.get("action", ""),
        "original_label": item.get("label", ""),
        "predicted": item.get("predicted", ""),
        "score": item.get("score"),
        "notes": item.get("note", ""),
    }


def _manifest_summary(root: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    splits: dict[str, int] = {}
    sources: dict[str, int] = {}
    for record in records:
        split = str(record.get("split", "review"))
        source = str(record.get("source", "review"))
        splits[split] = splits.get(split, 0) + 1
        sources[source] = sources.get(source, 0) + 1
    return {
        "root": root,
        "total": len(records),
        "positive": sum(1 for record in records if is_positive_label(str(record.get("label", "")))),
        "negative": sum(1 for record in records if is_negative_label(str(record.get("label", "")))),
        "unknown": sum(1 for record in records if not _is_training_label(str(record.get("label", "")))),
        "splits": dict(sorted(splits.items())),
        "sources": dict(sorted(sources.items())),
    }


def _count_by(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        value = str(item.get(key, "unknown") or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _optional_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _is_training_label(label: str) -> bool:
    return is_positive_label(label) or is_negative_label(label)


def _html_row(item: dict[str, Any], *, redact_paths: bool) -> str:
    training_class = "exclude" if item.get("status") in EXCLUDED_STATUSES else "train" if item.get("use_for_training") else ""
    path = str(item.get("path", ""))
    display_path = Path(path).name if redact_paths else path
    return (
        f'<tr class="{training_class}">'
        f"<td>{escape(str(item.get('status', '')))}</td>"
        f"<td>{escape(str(item.get('action', '')))}</td>"
        f"<td>{escape(str(item.get('label', '')))}</td>"
        f"<td>{escape(str(item.get('review_label', '')))}</td>"
        f"<td>{escape(str(item.get('predicted', '')))}</td>"
        f"<td>{escape(str(item.get('score', '')))}</td>"
        f"<td>{escape(str(item.get('source', '')))}</td>"
        f"<td>{escape(display_path)}</td>"
        f"<td>{escape(str(item.get('note', '')))}</td>"
        "</tr>"
    )
