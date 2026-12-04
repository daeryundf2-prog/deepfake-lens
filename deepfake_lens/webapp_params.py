from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Final, Literal
from urllib.parse import parse_qs


MAX_WEB_SCAN_FILES: Final = 5_000
MAX_WEB_COMPARE_FILES: Final = 500
MAX_WEB_COMPARE_MODELS: Final = 4
MAX_CONCURRENT_WEB_COMPUTE: Final = 2
MAX_WEB_WORKERS: Final = 8
MAX_WEB_FILE_BYTES: Final = 2 * 1024 * 1024 * 1024
MAX_WEB_PER_FILE_TIMEOUT_SECONDS: Final = 3_600.0
MAX_WEB_AUDIO_ANALYSIS_SECONDS: Final = 600.0
MAX_WEB_CHECKPOINT_EVERY: Final = 5_000
MAX_WEB_CHUNK_SIZE: Final = 5_000


@dataclass(frozen=True, slots=True)
class ResourceParameterError(ValueError):
    field: str
    raw_value: str
    reason: Literal["malformed", "non_finite", "out_of_range"]
    minimum: int | float | None
    maximum: int | float

    def __str__(self) -> str:
        return f"{self.field} must be between {self.minimum} and {self.maximum}: {self.raw_value!r}"

    def to_payload(self) -> dict[str, object]:
        return {
            "error": "invalid_resource_parameter",
            "message": "Resource parameter must be a finite number within the allowed range.",
            "field": self.field,
            "reason": self.reason,
            "value": self.raw_value,
            "minimum": self.minimum,
            "maximum": self.maximum,
        }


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

def _int_param(
    params: dict[str, list[str]],
    key: str,
    default: int,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    raw_value = params.get(key, [str(default)])[0]
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        if max_value is not None:
            raise ResourceParameterError(key, raw_value, "malformed", min_value, max_value) from None
        value = default
    if max_value is not None and ((min_value is not None and value < min_value) or value > max_value):
        raise ResourceParameterError(key, raw_value, "out_of_range", min_value, max_value)
    if min_value is not None:
        return max(min_value, value)
    return value

def _optional_int_param(
    params: dict[str, list[str]],
    key: str,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int | None:
    values = params.get(key)
    if values is None:
        return None
    raw_value = values[0].strip()
    if not raw_value:
        if max_value is not None:
            raise ResourceParameterError(key, raw_value, "malformed", min_value, max_value)
        return None
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        if max_value is not None:
            raise ResourceParameterError(key, raw_value, "malformed", min_value, max_value) from None
        return None
    if max_value is not None and ((min_value is not None and value < min_value) or value > max_value):
        raise ResourceParameterError(key, raw_value, "out_of_range", min_value, max_value)
    if min_value is not None:
        return max(min_value, value)
    return value

def _optional_float_param(
    params: dict[str, list[str]],
    key: str,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
) -> float | None:
    values = params.get(key)
    if values is None:
        return None
    raw_value = values[0].strip()
    if not raw_value:
        if max_value is not None:
            raise ResourceParameterError(key, raw_value, "malformed", min_value, max_value)
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        if max_value is not None:
            raise ResourceParameterError(key, raw_value, "malformed", min_value, max_value) from None
        return None
    if max_value is not None and not isfinite(value):
        raise ResourceParameterError(key, raw_value, "non_finite", min_value, max_value)
    if max_value is not None and ((min_value is not None and value < min_value) or value > max_value):
        raise ResourceParameterError(key, raw_value, "out_of_range", min_value, max_value)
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
