from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

def _copy_original_media(target: Path, output_root: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    source_files = _source_files_for_copy(target, output_root=output_root)
    for source in source_files:
        relative = source.name if target.is_file() else source.relative_to(target).as_posix()
        destination = output_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        records.append(
            {
                "relative_path": relative,
                "path": str(destination),
                "sha256": _file_sha256(source),
                "size_bytes": source.stat().st_size,
            }
        )
    return records

def _source_files_for_copy(target: Path, *, output_root: Path) -> list[Path]:
    if target.is_file() and not target.is_symlink():
        return [target]
    if not target.is_dir():
        return []
    output_resolved = output_root.resolve()
    files = []
    for child in sorted(target.rglob("*")):
        if not child.is_file() or child.is_symlink():
            continue
        if _is_generated_sidecar_file(child):
            continue
        if _is_relative_to(child.resolve(), output_resolved):
            continue
        files.append(child)
    return files

def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True

def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _is_generated_sidecar_file(path: Path) -> bool:
    return path.name == ".deepfake-lens-scan-cache.json" or path.name.endswith(
        (".ivy.json", ".model.json", ".audio-model.json", ".ocr.txt", ".c2pa.json", ".contentcredentials.json", ".content-credentials.json", ".provenance.json")
    )

def _reproduce_command(
    target: Path,
    artifact_root: Path,
    pixel_mode: str,
    model_path: Path | str | None,
    video_sample_seconds: float,
    threshold: int,
    *,
    include_original_media: bool,
) -> str:
    model_arg = f" --model-path {model_path}" if model_path else ""
    original_media_arg = " --include-original-media" if include_original_media else ""
    return (
        f"python -m deepfake_lens report {target} --artifact-root {artifact_root} --out {artifact_root / 'case.json'} "
        f"--md-out {artifact_root / 'case.md'} --html-out {artifact_root / 'case.html'} --pixel {pixel_mode}"
        f"{model_arg} --video-sample-seconds {video_sample_seconds} --threshold {threshold}{original_media_arg}"
    )
