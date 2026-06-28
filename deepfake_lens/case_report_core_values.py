from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

from .audio import SUPPORTED_AUDIO_EXTENSIONS
from .video import SUPPORTED_VIDEO_EXTENSIONS

STRICT_REDACTED_BASENAME = "[redacted-basename]"

def _case_contract(function_name: str, *args: object, **kwargs: object) -> object:
    module = importlib.import_module("deepfake_lens.case_report_contract")
    function = getattr(module, function_name)
    if not callable(function):
        return {}
    return function(*args, **kwargs)

def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}

def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]

def _list_value(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return value

def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if not isinstance(value, str):
        return default
    try:
        return int(value)
    except ValueError:
        return default

def _compact_scan(scan_payload: dict[str, object]) -> dict[str, object]:
    if not scan_payload:
        return {}
    items = _list_value(scan_payload.get("items"))
    return {"summary": scan_payload.get("summary", {}), "top_items": items[:20]}

def _compact_video(video_payload: dict[str, object]) -> dict[str, object]:
    report = _dict_value(video_payload.get("report"))
    plan = _dict_value(video_payload.get("plan"))
    return {
        "plan_count": plan.get("count", 0),
        "extract": video_payload.get("extract", {}),
        "report": report,
    }

def _compact_audio(audio_payload: dict[str, object]) -> dict[str, object]:
    if not audio_payload:
        return {}
    items = _list_value(audio_payload.get("items"))
    return {
        "summary": audio_payload.get("summary", {}),
        "extract_results": audio_payload.get("extract_results", []),
        "top_items": items[:10],
    }

def _artifact_map(**kwargs: Path | None) -> dict[str, str]:
    return {key: str(value) for key, value in kwargs.items() if value is not None}

def _stable_case_hash(fingerprint: dict[str, object]) -> str:
    digest = str(fingerprint.get("sha256") or "")
    if digest:
        return digest
    raw = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def _bounded_threshold(value: int) -> int:
    return max(0, min(101, int(round(float(value)))))

def _should_scan_target(path: Path) -> bool:
    return path.is_dir() or path.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS

def _media_kind(path: Path) -> str:
    if path.is_dir():
        return "folder"
    if path.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS:
        return "video"
    if path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS:
        return "audio"
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        return "image"
    if path.suffix.lower() in {".txt", ".md"}:
        return "text"
    return "unknown"

def _scan_limitations(scan_payload: dict[str, object]) -> list[str]:
    rows = []
    for item_value in _list_value(scan_payload.get("items")):
        if isinstance(item_value, dict):
            result = _dict_value(_dict_value(item_value).get("result"))
            rows.extend(_string_list(result.get("limitations")))
    return rows[:20]

def _scan_next_checks(scan_payload: dict[str, object]) -> list[str]:
    rows = []
    for item_value in _list_value(scan_payload.get("items")):
        if isinstance(item_value, dict):
            result = _dict_value(_dict_value(item_value).get("result"))
            rows.extend(_string_list(result.get("next_checks")))
    return rows[:20]

def _video_limitations(video_payload: dict[str, object]) -> list[str]:
    report = _dict_value(video_payload.get("report"))
    return _string_list(report.get("notes"))

def _video_next_checks(video_payload: dict[str, object]) -> list[str]:
    if not video_payload:
        return []
    return ["영상 의심 구간은 원본 FPS 기준으로 더 촘촘히 재샘플링해 재검토하세요."]

def _audio_limitations(audio_payload: dict[str, object]) -> list[str]:
    if not audio_payload:
        return []
    rows = _string_list(audio_payload.get("limitations"))
    for item_value in _list_value(audio_payload.get("items")):
        if isinstance(item_value, dict):
            rows.extend(_string_list(_dict_value(item_value).get("limitations")))
    return rows[:20]

def _audio_next_checks(audio_payload: dict[str, object]) -> list[str]:
    if not audio_payload:
        return []
    return ["음성 의심 구간은 원본 무손실 오디오와 ASVspoof/MLAAD/WaveFake holdout 보정 모델로 재검증하세요."]

def _redaction_policy(*, redact_paths: bool, strict_redaction: bool) -> str:
    if strict_redaction:
        return "strict_path_and_basename"
    if redact_paths:
        return "path_only"
    return "none"

def _display_path(path: Path, *, redact: bool, strict: bool = False) -> str:
    if strict:
        return STRICT_REDACTED_BASENAME
    return path.name if redact else str(path)

def _dedupe(items: list[str]) -> list[str]:
    seen = set()
    output = []
    for item in items:
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        output.append(text)
    return output

def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
