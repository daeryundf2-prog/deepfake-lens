from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs

def _query_payload(query: str) -> dict[str, object]:
    payload: dict[str, object] = {}
    for key, values in parse_qs(query).items():
        payload[key] = values if len(values) > 1 else values[0]
    return payload

def _bool_param(params: dict[str, list[str]], key: str) -> bool:
    return params.get(key, ["false"])[0].lower() in {"1", "true", "yes", "on"}

def _folder_param(params: dict[str, list[str]], default_folder: Path | None) -> Path:
    value = params.get("folder", [str(default_folder or ".")])[0].strip()
    return Path(value or str(default_folder or ".")).expanduser()

def _int_param(params: dict[str, list[str]], key: str, default: int, *, min_value: int | None = None) -> int:
    raw_value = params.get(key, [str(default)])[0]
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        value = default
    if min_value is not None:
        return max(min_value, value)
    return value

def _optional_int_param(params: dict[str, list[str]], key: str, *, min_value: int | None = None) -> int | None:
    raw_value = params.get(key, [""])[0].strip()
    if not raw_value:
        return None
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None
    if min_value is not None:
        return max(min_value, value)
    return value

def _optional_float_param(params: dict[str, list[str]], key: str, *, min_value: float | None = None) -> float | None:
    raw_value = params.get(key, [""])[0].strip()
    if not raw_value:
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    if min_value is not None:
        return max(min_value, value)
    return value

def _optional_path(value: str) -> Path | None:
    value = value.strip()
    return Path(value).expanduser() if value else None

def _download_name(path: Path) -> str:
    name = path.name.strip() or "deepfake-lens-report.json"
    return name.replace("\r", "_").replace("\n", "_").replace('"', "_")

def _download_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".json", ".jsonl"}:
        return "application/json; charset=utf-8"
    if suffix in {".md", ".txt", ".log"}:
        return "text/plain; charset=utf-8"
    if suffix == ".html":
        return "text/html; charset=utf-8"
    return "application/octet-stream"

def _multi_values(params: dict[str, list[str]], key: str) -> list[str]:
    values = params.get(key, [])
    expanded: list[str] = []
    for value in values:
        expanded.extend(part.strip() for part in value.split(",") if part.strip())
    return expanded

def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
