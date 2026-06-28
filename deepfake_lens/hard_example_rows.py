from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from .datasets import file_fingerprint

AI_LABELS = {"ai", "ai_generated", "fake", "synthetic"}
REAL_LABELS = {"real", "human", "camera", "camera_or_human_likely"}


def read_json(path: Path | str) -> dict[str, object]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return mapping(payload)


def mapping(value: object) -> dict[str, object]:
    return dict(cast(dict[str, object], value)) if isinstance(value, dict) else {}


def dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    rows: list[dict[str, object]] = []
    for row in value:
        if isinstance(row, dict):
            rows.append(dict(cast(dict[str, object], row)))
    return rows


def strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def path_kw(values: dict[str, object], key: str) -> Path | str | None:
    value = values.get(key)
    return value if isinstance(value, Path | str) else None


def int_value(value: object, *, default: int = 0) -> int:
    return value if isinstance(value, int) else default


def float_value(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def fingerprint(row: dict[str, object]) -> str:
    direct = str(row.get("file_sha256") or row.get("fingerprint") or row.get("sha256") or row.get("checksum_sha256") or "")
    if direct:
        return direct
    path = str(row.get("path", ""))
    return file_fingerprint(path) if path else ""


def media_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}:
        return "video"
    if suffix in {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}:
        return "audio"
    return "image" if suffix in {".jpg", ".jpeg", ".png", ".webp"} else "unknown"


def prediction(row: dict[str, object]) -> str:
    return str(row.get("predicted_label", row.get("content_class", row.get("predicted", ""))))


def current_status(failure_mode: str, current_predicted: str, current: dict[str, object]) -> str:
    if failure_mode == "false_positive":
        return "still_failing" if current_predicted in AI_LABELS else "fixed"
    if failure_mode == "false_negative":
        return "fixed" if current_predicted in AI_LABELS else "still_failing"
    if failure_mode == "source_confusion":
        return "fixed" if current.get("correct") is True else "still_failing"
    return "fixed" if float_value(current.get("confidence")) >= 0.35 and not current.get("unknown") else "still_failing"


def current_index(*, current_eval_path: Path | str | None, current_source_eval_path: Path | str | None) -> dict[str, dict[str, object]]:
    rows: list[dict[str, object]] = []
    if current_eval_path:
        rows.extend(all_eval_rows(read_json(current_eval_path)))
    if current_source_eval_path:
        rows.extend(dict_rows(read_json(current_source_eval_path).get("items")))
    index: dict[str, dict[str, object]] = {}
    for row in rows:
        for key in (fingerprint(row), str(row.get("path", ""))):
            if key:
                index[key] = row
    return index


def all_eval_rows(payload: dict[str, object]) -> list[dict[str, object]]:
    case_summary = mapping(payload.get("case_summary"))
    return dict_rows(payload.get("items")) + dict_rows(case_summary.get("false_positives")) + dict_rows(case_summary.get("false_negatives"))


def eval_cases(payload: dict[str, object], *, max_cases: int) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    case_summary = mapping(payload.get("case_summary"))
    false_positives = [dict(row) for row in dict_rows(case_summary.get("false_positives"))]
    false_negatives = [dict(row) for row in dict_rows(case_summary.get("false_negatives"))]
    if false_positives or false_negatives:
        return false_positives[:max_cases], false_negatives[:max_cases]
    for row in dict_rows(payload.get("items")):
        expected = str(row.get("label", row.get("expected", "")))
        predicted = prediction(row)
        if expected in REAL_LABELS and predicted in AI_LABELS:
            false_positives.append(dict(row))
        if expected in AI_LABELS and predicted in REAL_LABELS:
            false_negatives.append(dict(row))
    return false_positives[:max_cases], false_negatives[:max_cases]


def active_learning_rows(
    false_positives: list[dict[str, object]],
    false_negatives: list[dict[str, object]],
    confusions: list[dict[str, object]],
    low_confidence: list[dict[str, object]],
    *,
    max_cases: int,
) -> list[dict[str, object]]:
    rows = []
    for reason, priority, source_rows in (("false_positive", "P0", false_positives), ("false_negative", "P0", false_negatives), ("source_confusion", "P1", confusions), ("low_confidence_or_unknown", "P2", low_confidence)):
        for source_row in source_rows:
            row = dict(source_row)
            row.update({"reason": reason, "priority": priority, "expected": str(source_row.get("expected", source_row.get("label", ""))), "predicted": prediction(source_row), "suggested_split": "review"})
            rows.append(row)
            if len(rows) >= max_cases:
                return rows
    return rows


def recommendations(
    confusion_counts: dict[str, int],
    false_positives: list[dict[str, object]],
    false_negatives: list[dict[str, object]],
    low_confidence: list[dict[str, object]],
) -> list[str]:
    values = []
    if false_positives:
        values.append(f"Review {len(false_positives)} false positives and keep confirmed camera/human cases in hard-regression review, not training.")
    if false_negatives:
        values.append(f"Review {len(false_negatives)} false negatives and keep confirmed AI cases in hard-regression review until leakage checks pass.")
    for key, count in list(confusion_counts.items())[:5]:
        expected = key.split("->", 1)[0]
        values.append(f"Collect at least {max(10, count * 5)} more reviewed `{expected}` source samples; top confusion `{key}` occurred {count} time(s).")
    if low_confidence:
        values.append(f"Route {len(low_confidence)} low-confidence/unknown source rows through human review before retraining.")
    if not values:
        values.append("No hard examples found in provided artifacts; keep a held-out review manifest for future runs.")
    return values


def confusion_counts(rows: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = f"{row.get('expected', '')}->{row.get('predicted', '')}"
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def manifest_rows(path: Path | str | None) -> list[dict[str, object]]:
    if path is None:
        return []
    payload = read_json(path)
    return dict_rows(payload.get("records")) or dict_rows(payload.get("items"))
