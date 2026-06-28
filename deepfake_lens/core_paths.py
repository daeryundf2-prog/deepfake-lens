from __future__ import annotations

from pathlib import Path
from typing import Iterable


class PathListBoundaryError(ValueError):
    def __init__(self, root: Path, entry: Path, resolved: Path) -> None:
        self.root = root
        self.entry = entry
        self.resolved = resolved
        super().__init__(f"path-list entry escapes scan folder: {entry} -> {resolved} is outside {root}")


def _selected_paths(
    root: Path,
    *,
    recursive: bool,
    max_files: int,
    allow_symlinks: bool,
    path_list: list[Path] | None,
) -> tuple[list[Path], bool]:
    paths: list[Path] = []
    capped = False
    iterator = _iter_files(root, recursive=recursive, allow_symlinks=allow_symlinks) if path_list is None else _iter_path_list(root, path_list, allow_symlinks=allow_symlinks)
    for path in iterator:
        if len(paths) >= max_files:
            capped = True
            break
        paths.append(path)
    return paths, capped


def _iter_path_list(root: Path, path_list: list[Path], *, allow_symlinks: bool) -> Iterable[Path]:
    resolved_root = root.resolve()
    for raw_path in path_list:
        path = raw_path if raw_path.is_absolute() else root / raw_path
        resolved_path = path.resolve(strict=False)
        contained_relative = _ensure_contained_path(resolved_root, raw_path, resolved_path)
        contained_path = root / contained_relative
        if path.is_symlink() and not allow_symlinks:
            continue
        if contained_path.is_file() and not _is_sidecar_file(contained_path):
            yield contained_path


def _ensure_contained_path(root: Path, entry: Path, resolved: Path) -> Path:
    try:
        return resolved.relative_to(root)
    except ValueError as exc:
        raise PathListBoundaryError(root, entry, resolved) from exc


def _iter_files(root: Path, *, recursive: bool, allow_symlinks: bool = False) -> Iterable[Path]:
    iterator = root.rglob("*") if recursive else root.iterdir()
    for path in iterator:
        if path.is_symlink() and not allow_symlinks:
            continue
        if path.is_file():
            if _is_sidecar_file(path):
                continue
            yield path


def _is_sidecar_file(path: Path) -> bool:
    return path.name in {".deepfake-lens-scan-cache.json", "SOURCE.json"} or path.name.endswith(
        (".ivy.json", ".model.json", ".audio-model.json", ".ocr.txt", ".c2pa.json", ".contentcredentials.json", ".content-credentials.json", ".provenance.json")
    )


def _read_prefix(path: Path, limit: int) -> bytes:
    with path.open("rb") as handle:
        return handle.read(max(0, limit))


def _display_path(path: Path, *, root: Path | None) -> str:
    try:
        return str(path.relative_to(root)) if root else str(path)
    except ValueError:
        return str(path)
