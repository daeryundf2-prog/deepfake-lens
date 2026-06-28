from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path

from .reproducibility import build_path_fingerprint

CASE_REPORT_SCHEMA_VERSION = "case-report-schema-v2"
SUPPORTED_EVIDENCE_CLASSES = [
    "ai_generated",
    "manipulated",
    "edited_or_transcoded",
    "metadata_anomaly",
    "verified_watermark_or_provenance",
    "unsupported",
    "review_needed",
]
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}


def build_case_report_schema() -> dict[str, object]:
    return {
        "version": CASE_REPORT_SCHEMA_VERSION,
        "required_sections": [
            "target",
            "analysis",
            "verdict",
            "file_evidence",
            "evidence_cards",
            "evidence_package_manifest",
            "case_explanation",
            "claim_boundary",
            "evidence_basis_summary",
            "reproducibility",
        ],
        "supported_evidence_classes": SUPPORTED_EVIDENCE_CLASSES,
    }


def build_case_file_evidence(
    target: Path,
    *,
    scan_payload: dict[str, object],
    video_payload: dict[str, object],
    audio_payload: dict[str, object],
    claim_level: str,
    threshold_basis: dict[str, object],
    model_profile_version: str,
    limitations: list[str],
    reproduce_command: str,
    redact_paths: bool,
    strict_redaction: bool = False,
) -> list[dict[str, object]]:
    scan_rows = _scan_index(scan_payload)
    video_rows = _path_index(_dict_rows(_mapping(video_payload.get("report")).get("videos")))
    audio_rows = _path_index(_dict_rows(audio_payload.get("items")))
    rows = []
    for path in _target_files(target):
        result = scan_rows.get(path.name) or scan_rows.get(str(path))
        evidence_classes = _evidence_classes(path, result, video_rows.get(path.name), audio_rows.get(path.name))
        rows.append(
            {
                "path": _display_path(path, redact=redact_paths, strict=strict_redaction),
                "relative_path": path.name if target.is_file() else str(path.relative_to(target)),
                "sha256": _file_sha256(path),
                "size_bytes": path.stat().st_size,
                "media_kind": _media_kind(path),
                "mime_type": mimetypes.guess_type(str(path))[0] or "",
                "status": _status(evidence_classes, result),
                "evidence_classes": evidence_classes,
                "claim_level": claim_level,
                "threshold_basis": threshold_basis,
                "model_profile_version": model_profile_version,
                "limitations": limitations[:8],
                "reproduce_command": reproduce_command,
            }
        )
    return rows


def build_evidence_package_manifest(
    artifact_root: Path,
    *,
    artifacts: dict[str, str],
    target: Path,
    source_media_policy: dict[str, object],
) -> dict[str, object]:
    include_source = bool(source_media_policy.get("include_original_media"))
    return {
        "version": "deepfake-lens-evidence-package-manifest-v2",
        "artifact_root": str(artifact_root),
        "source_media_policy": source_media_policy,
        "artifacts": _artifact_rows(artifacts, include_source=include_source),
        "excluded_source_media": [] if include_source else _source_rows(target),
        "included_source_media": _copied_rows(source_media_policy.get("copied_originals")) if include_source else [],
    }


def _target_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    return [path for path in sorted(target.rglob("*")) if path.is_file()]


def _scan_index(scan_payload: dict[str, object]) -> dict[str, dict[str, object]]:
    index: dict[str, dict[str, object]] = {}
    for row in _dict_rows(scan_payload.get("items")):
        path = str(row.get("path", ""))
        result = _mapping(row.get("result"))
        if path:
            index[path] = result
            index[Path(path).name] = result
    return index


def _path_index(rows: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    index: dict[str, dict[str, object]] = {}
    for row in rows:
        path = str(row.get("path") or row.get("video_path") or row.get("audio_path") or "")
        if path:
            index[path] = row
            index[Path(path).name] = row
    return index


def _evidence_classes(
    path: Path,
    result: dict[str, object] | None,
    video_row: dict[str, object] | None,
    audio_row: dict[str, object] | None,
) -> list[str]:
    classes: list[str] = []
    media_kind = _media_kind(path)
    if media_kind == "unsupported":
        classes.append("unsupported")
    if media_kind in {"video", "audio"}:
        classes.append("edited_or_transcoded")
    if video_row:
        classes.append("manipulated")
    if audio_row:
        classes.append("manipulated")
    if result:
        content_class = str(result.get("content_class", ""))
        if content_class == "ai_generated":
            classes.append("ai_generated")
        if content_class == "review_needed":
            classes.append("review_needed")
        provenance = _mapping(result.get("content_provenance"))
        if provenance.get("status") == "verified":
            classes.append("verified_watermark_or_provenance")
        if _has_metadata_signal(result):
            classes.append("metadata_anomaly")
    if not classes:
        classes.append("review_needed")
    return _dedupe(classes)


def _status(evidence_classes: list[str], result: dict[str, object] | None) -> str:
    if "unsupported" in evidence_classes:
        return "unsupported"
    if result and result.get("content_class"):
        return str(result.get("content_class"))
    if "manipulated" in evidence_classes or "ai_generated" in evidence_classes:
        return "suspicious"
    return "review_needed"


def _artifact_rows(artifacts: dict[str, str], *, include_source: bool) -> list[dict[str, object]]:
    rows = []
    for name, raw_path in artifacts.items():
        path = Path(raw_path)
        if not path.exists():
            continue
        if not include_source and "original-media" in path.parts:
            continue
        fingerprint = build_path_fingerprint(path)
        rows.append(
            {
                "name": name,
                "path": str(path),
                "kind": fingerprint.get("kind", "file"),
                "sha256": fingerprint.get("sha256", ""),
                "size_bytes": fingerprint.get("size_bytes", 0),
            }
        )
    return rows


def _source_rows(target: Path) -> list[dict[str, object]]:
    return [
        {
            "path": str(path),
            "relative_path": path.name if target.is_file() else str(path.relative_to(target)),
            "sha256": _file_sha256(path),
            "size_bytes": path.stat().st_size,
            "media_kind": _media_kind(path),
        }
        for path in _target_files(target)
    ]


def _copied_rows(value: object) -> list[dict[str, object]]:
    rows = []
    for row in _dict_rows(value):
        rows.append({"relative_path": row.get("relative_path", ""), "sha256": row.get("sha256", ""), "size_bytes": row.get("size_bytes", 0)})
    return rows


def _has_metadata_signal(result: dict[str, object]) -> bool:
    for signal in _dict_rows(result.get("signals")):
        title = str(signal.get("title", "")).lower()
        if "metadata" in title or "메타데이터" in title:
            return True
    return False


def _media_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    if suffix in AUDIO_EXTENSIONS:
        return "audio"
    return "unsupported"


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _display_path(path: Path, *, redact: bool, strict: bool = False) -> str:
    if strict:
        return "[redacted-basename]"
    return path.name if redact else str(path)


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [_mapping(item) for item in value]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
