from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .dataset_fingerprints import file_fingerprint
from .dataset_manifest_public import _canonical_preset, _manifest_root, _read_manifest_rows, _record_from_manifest_row
from .dataset_media import _dimensions_for, _media_for_path, _size_for
from .dataset_metadata import (_citation_for, _generator_for, _label_for, _license_for, _mask_for, _source_for, _source_identity_for, _split_for)
from .dataset_paths import _relative_path
from .dataset_types import DATASET_MANIFEST_VERSION, DATASET_METADATA_FILENAMES, GROUND_TRUTH_SCHEMA_VERSION, SUPPORTED_DATASET_EXTENSIONS, DatasetRecord, DatasetSummary
from .dataset_values import is_negative_label, is_positive_label

def discover_dataset(root: Path | str, *, recursive: bool = True, max_files: int | None = None) -> tuple[DatasetSummary, list[DatasetRecord]]:
    root_path = Path(root)
    iterator = root_path.rglob("*") if recursive else root_path.iterdir()
    records: list[DatasetRecord] = []
    for path in iterator:
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_DATASET_EXTENSIONS:
            continue
        if path.name in DATASET_METADATA_FILENAMES or path.name.endswith((".ivy.json", ".model.json")) or ".mask." in path.name:
            continue
        label = _label_for(path, root_path)
        split = _split_for(path, root_path)
        source = _source_for(path, root_path, label, split)
        generator = _generator_for(path, root_path, label, source)
        source_label, source_family, source_confidence = _source_identity_for(path, root_path, label=label, source=source, generator=generator)
        width, height = _dimensions_for(path)
        records.append(
            DatasetRecord(
                str(path),
                label,
                split,
                source,
                _mask_for(path),
                generator=generator,
                source_label=source_label,
                source_family=source_family,
                source_confidence=source_confidence,
                media_type=_media_for_path(path) or "",
                citation_url=_citation_for(path, root_path),
                license=_license_for(path, root_path),
                width=width,
                height=height,
                size_bytes=_size_for(path),
            )
        )
        if max_files is not None and len(records) >= max_files:
            break
    return _summary(root_path, records), records


def write_manifest(
    root: Path | str,
    output_path: Path | str,
    *,
    recursive: bool = True,
    include_fingerprints: bool = False,
) -> tuple[DatasetSummary, list[DatasetRecord]]:
    summary, records = discover_dataset(root, recursive=recursive)
    payload_records = [_record_payload(record, include_fingerprints=include_fingerprints) for record in records]
    payload = {"version": DATASET_MANIFEST_VERSION, "schema_version": GROUND_TRUTH_SCHEMA_VERSION, "summary": summary.to_json(), "records": payload_records}
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary, records


def build_checksum_manifest(root: Path | str, *, recursive: bool = True, exclude_path: Path | str | None = None) -> dict[str, object]:
    root_path = Path(root)
    excluded = Path(exclude_path).resolve() if exclude_path else None
    iterator = root_path.rglob("*") if recursive else root_path.iterdir()
    rows = []
    for path in sorted(iterator, key=lambda item: str(item)):
        if not path.is_file():
            continue
        if excluded and path.resolve() == excluded:
            continue
        rows.append(
            {
                "path": _relative_path(path, root_path),
                "sha256": file_fingerprint(path),
                "size_bytes": _size_for(path),
            }
        )
    return {
        "version": "deepfake-lens-checksum-manifest-v1",
        "root": str(root_path),
        "count": len(rows),
        "rows": rows,
    }


def write_checksum_manifest(
    root: Path | str,
    output_path: Path | str,
    *,
    recursive: bool = True,
) -> dict[str, object]:
    output = Path(output_path)
    payload = build_checksum_manifest(root, recursive=recursive, exclude_path=output)
    lines = [
        "# deepfake-lens-checksum-manifest-v1",
        f"# root: {payload['root']}",
    ]
    rows = payload.get("rows")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        lines.append(f"{row.get('sha256', '')}  {row.get('path', '')}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def load_dataset_manifest(
    input_path: Path | str,
    *,
    root: Path | str | None = None,
    max_files: int | None = None,
    preset: str = "auto",
) -> tuple[DatasetSummary, list[DatasetRecord]]:
    input_file = Path(input_path)
    root_path = Path(root) if root else _manifest_root(input_file) or input_file.parent
    rows = _read_manifest_rows(input_file)
    dataset_preset = _canonical_preset(preset, input_file=input_file, root=root_path)
    records = [_record_from_manifest_row(row, root_path, preset=dataset_preset) for row in rows]
    if max_files is not None:
        records = records[:max_files]
    summary = _summary(root_path, records)
    return summary, records


def import_manifest(input_path: Path | str, *, root: Path | str | None = None, preset: str = "auto") -> dict[str, object]:
    input_file = Path(input_path)
    root_path = Path(root) if root else _manifest_root(input_file) or input_file.parent
    dataset_preset = _canonical_preset(preset, input_file=input_file, root=root_path)
    summary, records = load_dataset_manifest(input_file, root=root_path, preset=dataset_preset)
    root_path = Path(summary.root)
    rows = _read_manifest_rows(input_file)
    return {
        "version": DATASET_MANIFEST_VERSION,
        "schema_version": GROUND_TRUTH_SCHEMA_VERSION,
        "summary": summary.to_json(),
        "records": [_imported_record_payload(record, root_path) for record in records],
        "import": {
            "source": str(input_file),
            "root": str(root_path),
            "preset": dataset_preset,
            "row_count": len(rows),
            "accepted_records": len(records),
        },
    }


def write_imported_manifest(input_path: Path | str, output_path: Path | str, *, root: Path | str | None = None, preset: str = "auto") -> dict[str, object]:
    payload = import_manifest(input_path, root=root, preset=preset)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _imported_record_payload(record: DatasetRecord, root: Path) -> dict[str, object]:
    payload = _record_payload(record, include_fingerprints=False)
    payload["path"] = _relative_path(Path(record.path), root)
    if record.mask_path:
        payload["mask_path"] = _relative_path(Path(record.mask_path), root)
    return payload


def _summary(root: Path, records: list[DatasetRecord]) -> DatasetSummary:
    splits: dict[str, int] = {}
    sources: dict[str, int] = {}
    source_labels: dict[str, int] = {}
    for record in records:
        splits[record.split] = splits.get(record.split, 0) + 1
        sources[record.source] = sources.get(record.source, 0) + 1
        if record.source_label:
            source_labels[record.source_label] = source_labels.get(record.source_label, 0) + 1
    return DatasetSummary(
        root=str(root),
        total=len(records),
        positive=sum(1 for record in records if is_positive_label(record.label)),
        negative=sum(1 for record in records if is_negative_label(record.label)),
        unknown=sum(1 for record in records if record.label == "unknown"),
        splits=splits,
        sources=sources,
        source_labels=source_labels,
    )


def _record_payload(record: DatasetRecord, *, include_fingerprints: bool) -> dict[str, object]:
    payload = asdict(record)
    if include_fingerprints:
        payload["fingerprint"] = file_fingerprint(record.path)
    return payload
