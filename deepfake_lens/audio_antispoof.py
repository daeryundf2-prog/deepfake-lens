from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Final

from .audio_antispoof_metrics import audio_condition_tags, build_audio_anti_spoof_benchmark, build_audio_anti_spoof_model_profile
from .json_types import JsonObject, float_value, int_value, object_rows, object_value


AUDIO_ANTISPOOF_MANIFEST_VERSION: Final = "audio-antispoof-manifest-v1"
SPOOF_LABELS: Final = {"ai", "fake", "synthetic", "generated", "deepfake", "spoof"}
BONAFIDE_LABELS: Final = {"real", "human", "authentic", "original", "bonafide", "bona-fide", "bona_fide"}
REQUIRED_FIELDS: Final = (
    "path",
    "label",
    "language",
    "speaker",
    "tts_vocoder",
    "codec_name",
    "channels",
    "noise_condition",
    "replay_condition",
    "segment_duration_seconds",
)


def enrich_audio_report_with_manifest(
    report: JsonObject,
    manifest_path: Path | str,
    *,
    root: Path | str,
    threshold: int,
) -> JsonObject:
    manifest = Path(manifest_path)
    root_path = Path(root)
    records = _load_manifest_records(manifest)
    extract_sources = _extract_sources_by_output(report)
    enriched: list[JsonObject] = []
    matched_indices: set[int] = set()
    for row in object_rows(report.get("items")):
        match_index, record = _match_record(row, records, root_path, extract_sources)
        enriched_row = dict(row)
        if record:
            matched_indices.add(match_index)
            manifest_row = _public_manifest_record(record)
            enriched_row["audio_manifest"] = manifest_row
            enriched_row["ground_truth_label"] = _canonical_label(record.get("label"))
            enriched_row["condition_tags"] = audio_condition_tags(manifest_row)
        else:
            enriched_row["audio_manifest"] = {}
            enriched_row["ground_truth_label"] = "unknown"
            enriched_row["condition_tags"] = []
        enriched_row["anti_spoof_model_profile"] = build_audio_anti_spoof_model_profile(enriched_row)
        enriched.append(enriched_row)
    payload = dict(report)
    payload["items"] = enriched
    payload["manifest_summary"] = _manifest_summary(records, matched_indices, manifest)
    payload["anti_spoof_benchmark"] = build_audio_anti_spoof_benchmark(enriched, threshold=threshold)
    payload["config"] = {**object_value(report.get("config")), "manifest_path": str(manifest)}
    return payload


def _load_manifest_records(path: Path) -> list[JsonObject]:
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    source = object_value(payload)
    rows = object_rows(source.get("records")) or object_rows(source.get("items")) or object_rows(payload)
    return [dict(row) for row in rows]


def _extract_sources_by_output(report: JsonObject) -> dict[str, Path]:
    mapping: dict[str, Path] = {}
    for row in object_rows(report.get("extract_results")):
        out = str(row.get("out") or "")
        source = str(row.get("source") or "")
        if not out or not source:
            continue
        out_path = Path(out)
        mapping[str(out_path)] = Path(source)
        try:
            mapping[str(out_path.resolve())] = Path(source)
        except OSError:
            pass
    return mapping


def _match_record(row: JsonObject, records: list[JsonObject], root: Path, extract_sources: dict[str, Path]) -> tuple[int, JsonObject | None]:
    row_paths = _row_candidate_paths(row, extract_sources)
    row_sha = _sha256_for_first_existing(row_paths)
    for index, record in enumerate(records):
        record_paths = _record_candidate_paths(record, root)
        if row_paths & record_paths:
            return index, record
        if row_sha and row_sha == str(record.get("sha256") or ""):
            return index, record
    return -1, None


def _row_candidate_paths(row: JsonObject, extract_sources: dict[str, Path]) -> set[str]:
    path = Path(str(row.get("path") or ""))
    paths = _path_keys(path)
    source = extract_sources.get(str(path))
    if source is None:
        try:
            source = extract_sources.get(str(path.resolve()))
        except OSError:
            source = None
    if source is not None:
        paths |= _path_keys(source)
    return paths


def _record_candidate_paths(record: JsonObject, root: Path) -> set[str]:
    raw = str(record.get("path") or "")
    if not raw:
        return set()
    path = Path(raw)
    if not path.is_absolute():
        path = root / path
    return _path_keys(path) | {raw, Path(raw).name, Path(raw).stem}


def _path_keys(path: Path) -> set[str]:
    keys = {str(path), path.name, path.stem}
    try:
        keys.add(str(path.resolve()))
    except OSError:
        pass
    return keys


def _sha256_for_first_existing(paths: set[str]) -> str:
    for raw in paths:
        candidate = Path(raw)
        if not candidate.is_file():
            continue
        return hashlib.sha256(candidate.read_bytes()).hexdigest()
    return ""


def _public_manifest_record(record: JsonObject) -> JsonObject:
    return {
        "path": str(record.get("path") or ""),
        "source_media_type": str(record.get("source_media_type") or record.get("media_type") or "audio"),
        "label": _canonical_label(record.get("label")),
        "split": str(record.get("split") or ""),
        "source_dataset": str(record.get("source_dataset") or ""),
        "license": str(record.get("license") or ""),
        "citation_url": str(record.get("citation_url") or ""),
        "label_source": str(record.get("label_source") or ""),
        "language": str(record.get("language") or ""),
        "speaker": _speaker(record),
        "tts_vocoder": _tts_vocoder(record),
        "codec_name": str(record.get("codec_name") or record.get("codec") or ""),
        "channels": int_value(record.get("channels")),
        "sample_rate": int_value(record.get("sample_rate")),
        "noise_condition": str(record.get("noise_condition") or record.get("noise") or "unknown"),
        "replay_condition": str(record.get("replay_condition") or record.get("replay") or "unknown"),
        "segment_duration_seconds": float_value(record.get("segment_duration_seconds") or record.get("duration_seconds")),
    }


def _manifest_summary(records: list[JsonObject], matched_indices: set[int], path: Path) -> JsonObject:
    missing = _missing_required(records)
    labels: dict[str, int] = {}
    for record in records:
        label = _canonical_label(record.get("label"))
        labels[label] = labels.get(label, 0) + 1
    return {
        "version": AUDIO_ANTISPOOF_MANIFEST_VERSION,
        "path": str(path),
        "records": len(records),
        "matched_records": len(matched_indices),
        "unmatched_records": max(0, len(records) - len(matched_indices)),
        "label_counts": dict(sorted(labels.items())),
        "missing_required_field_count": len(missing),
        "missing_required_fields": missing[:50],
        "required_fields": list(REQUIRED_FIELDS),
        "claim_ceiling_without_heldout_scale": "sample-only",
    }


def _missing_required(records: list[JsonObject]) -> list[JsonObject]:
    missing: list[JsonObject] = []
    for index, record in enumerate(records):
        fields = [field for field in REQUIRED_FIELDS if not _field_present(record, field)]
        if fields:
            missing.append({"index": index, "path": str(record.get("path") or ""), "fields": fields})
    return missing


def _field_present(record: JsonObject, field: str) -> bool:
    if field == "speaker":
        return bool(_speaker(record))
    if field == "tts_vocoder":
        return bool(_tts_vocoder(record))
    if field == "codec_name":
        return bool(record.get("codec_name") or record.get("codec"))
    return bool(record.get(field))


def _speaker(record: JsonObject) -> str:
    return str(record.get("speaker") or record.get("speaker_id") or record.get("speaker_name") or "")


def _tts_vocoder(record: JsonObject) -> str:
    return str(record.get("tts_vocoder") or record.get("vocoder") or record.get("tts_model") or record.get("generator") or "")


def _canonical_label(value: object) -> str:
    label = str(value or "").strip().lower()
    if label in SPOOF_LABELS:
        return "spoof"
    if label in BONAFIDE_LABELS:
        return "bonafide"
    return "unknown"
