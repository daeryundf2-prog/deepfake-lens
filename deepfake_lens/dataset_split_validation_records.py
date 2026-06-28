from __future__ import annotations

from pathlib import Path

from .dataset_fingerprints import file_fingerprint
from .dataset_media import _media_for_path
from .dataset_values import is_positive_label
from .dataset_paths import _is_local_citation_reference, _manifest_path_security, _resolve_manifest_path
from .dataset_types import BLOCKED_SPLIT_ROLE_USES, COMMERCIAL_MEDIA_TYPES, DatasetRecord
from .dataset_values import (_bool_value, _canonical_label, _canonical_media_type, _commercial_split, _looks_like_sha256, _optional_str, _split_allowed_uses)

def _split_validation_record(row: dict[str, object], root: Path) -> dict[str, object]:
    raw_path = _optional_str(row.get("path") or row.get("file") or row.get("filename"))
    path_security = _manifest_path_security(raw_path, root)
    raw_mask_path = _optional_str(row.get("mask_path") or row.get("mask"))
    fingerprint = _optional_str(row.get("fingerprint") or row.get("sha256") or row.get("checksum_sha256"))
    if not fingerprint and raw_path and path_security == "ok":
        fingerprint = file_fingerprint(_resolve_manifest_path(raw_path, root))
    media_type = _optional_str(row.get("media_type") or row.get("modality"))
    return {
        "path": raw_path,
        "path_security": path_security,
        "mask_path": raw_mask_path,
        "mask_path_security": _manifest_path_security(raw_mask_path, root) if raw_mask_path else "ok",
        "label": _canonical_label(_optional_str(row.get("label") or row.get("target"))),
        "split": _commercial_split(_optional_str(row.get("split"))),
        "fingerprint": fingerprint,
        "media_type": _canonical_media_type(media_type),
        "source_label": _optional_str(row.get("source_label") or row.get("source_key")),
        "source_dataset": _optional_str(row.get("source_dataset") or row.get("dataset") or row.get("source")),
        "license": _optional_str(row.get("license") or row.get("license_name") or row.get("license_url")),
        "citation_url": _optional_str(row.get("citation_url") or row.get("citation")),
        "perceptual_hash": _optional_str(row.get("perceptual_hash") or row.get("phash")),
        "independent_review": _bool_value(row.get("independent_review") or row.get("reviewed")),
        "label_source": _optional_str(row.get("label_source") or row.get("label_basis") or row.get("source_confidence")),
        "source_video_id": _optional_str(row.get("source_video_id")),
        "video_id": _optional_str(row.get("video_id")),
        "media_container_sha256": _optional_str(row.get("media_container_sha256")),
        "frame_cluster_id": _optional_str(row.get("frame_cluster_id")),
        "parent_media_id": _optional_str(row.get("parent_media_id")),
        "extraction_source": _optional_str(row.get("extraction_source")),
        "evaluation_only": _bool_value(row.get("evaluation_only") or row.get("test_only")),
        "test_only": _bool_value(row.get("test_only")),
        "prompt_id": _optional_str(row.get("prompt_id")),
        "project_id": _optional_str(row.get("project_id")),
        "export_batch_id": _optional_str(row.get("export_batch_id")),
        "generation_batch_id": _optional_str(row.get("generation_batch_id")),
        "speaker_id": _optional_str(row.get("speaker_id")),
        "voice_id": _optional_str(row.get("voice_id")),
        "source_family": _optional_str(row.get("source_family")),
        "generator": _optional_str(row.get("generator")),
        "task": _optional_str(row.get("task")),
        "evaluation_task": _optional_str(row.get("evaluation_task")),
        "benchmark_task": _optional_str(row.get("benchmark_task")),
        "allow_source_family_split_leakage": _bool_value(row.get("allow_source_family_split_leakage")),
        "allowed_uses": _split_allowed_uses(row),
    }


def _split_validation_label_blockers(records: list[dict[str, object]]) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        if str(record["label"]) == "unknown":
            blockers.append({"code": "unlabeled_data", "record": index, "path": record["path"]})
        if str(record["label_source"]).lower() in {"path", "directory", "folder", "filename", "path_inference"}:
            blockers.append({"code": "path_labeled_data", "record": index, "path": record["path"]})
        if not record["fingerprint"]:
            blockers.append({"code": "missing_fingerprint", "record": index, "path": record["path"]})
    return blockers


def _split_validation_role_blockers(records: list[dict[str, object]]) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        raw_uses = record["allowed_uses"]
        requested_uses = {value for value in raw_uses if isinstance(value, str)} if isinstance(raw_uses, list) else set()
        split = str(record["split"])
        blocked_uses = set(BLOCKED_SPLIT_ROLE_USES.get(split, set()))
        role = split
        if record["evaluation_only"]:
            blocked_uses.update(BLOCKED_SPLIT_ROLE_USES["evaluation-only"])
            role = "evaluation-only"
        illegal_uses = sorted(requested_uses & blocked_uses)
        if illegal_uses:
            blockers.append({"code": "illegal_split_role_use", "record": index, "path": record["path"], "role": role, "uses": illegal_uses})
    return blockers


def _split_validation_metadata_blockers(records: list[dict[str, object]], root: Path) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        path_security = str(record["path_security"])
        if path_security != "ok":
            blockers.append({"code": "path_traversal", "record": index, "path": record["path"], "detail": path_security})
        mask_path_security = str(record["mask_path_security"])
        if mask_path_security != "ok":
            blockers.append({"code": "mask_path_traversal", "record": index, "path": record["mask_path"], "detail": mask_path_security})
        media_type = str(record["media_type"])
        if not media_type:
            blockers.append({"code": "missing_media_type", "record": index, "path": record["path"]})
        elif media_type not in COMMERCIAL_MEDIA_TYPES:
            blockers.append({"code": "unsupported_media_type", "record": index, "path": record["path"], "media_type": media_type})
        fingerprint = str(record["fingerprint"])
        if fingerprint and not _looks_like_sha256(fingerprint):
            blockers.append({"code": "invalid_sha256", "record": index, "path": record["path"]})
        if not record["source_dataset"]:
            blockers.append({"code": "missing_source_dataset", "record": index, "path": record["path"]})
        if not record["license"]:
            blockers.append({"code": "missing_license", "record": index, "path": record["path"]})
        citation_url = str(record["citation_url"])
        if not citation_url:
            blockers.append({"code": "missing_citation_url", "record": index, "path": record["path"]})
        elif not citation_url.startswith(("http://", "https://")) and not _is_local_citation_reference(citation_url, root):
            blockers.append({"code": "invalid_citation_url", "record": index, "path": record["path"]})
        if is_positive_label(str(record["label"])) and not record["source_label"]:
            blockers.append({"code": "missing_source_label", "record": index, "path": record["path"]})
    return blockers


def _audit_validation_record(record: DatasetRecord) -> dict[str, object]:
    return {
        "path": record.path,
        "path_security": "ok",
        "mask_path": record.mask_path or "",
        "mask_path_security": "ok",
        "label": record.label,
        "split": _commercial_split(record.split),
        "fingerprint": "",
        "media_type": record.media_type or (_media_for_path(Path(record.path)) or "unspecified"),
        "source_label": record.source_label,
        "source_dataset": record.source,
        "license": record.license,
        "citation_url": record.citation_url,
        "perceptual_hash": "",
        "independent_review": False,
        "label_source": "",
        "evaluation_only": False,
        "test_only": False,
        "allowed_uses": [],
    }
