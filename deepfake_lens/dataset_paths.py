from __future__ import annotations

from pathlib import Path

def _relative_parts(path: Path, root: Path) -> tuple[str, ...]:
    try:
        return path.relative_to(root).parts
    except ValueError:
        return path.parts


def _manifest_path_security(value: str, root: Path) -> str:
    if not value:
        return "missing_path"
    path = Path(value).expanduser()
    root_resolved = root.expanduser().resolve(strict=False)
    candidate = path.resolve(strict=False) if path.is_absolute() else (root / path).expanduser().resolve(strict=False)
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return "path_outside_manifest_root"
    if not path.is_absolute() and not candidate.exists() and path.exists():
        try:
            path.resolve(strict=False).relative_to(root_resolved)
        except ValueError:
            return "path_outside_manifest_root"
    return "ok"


def _is_local_citation_reference(value: str, root: Path) -> bool:
    status = _manifest_path_security(value, root)
    if status != "ok":
        return False
    return _resolve_manifest_path(value, root).is_file()


def _relative_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _ensure_manifest_path_allowed(value: str, root: Path, *, field_name: str) -> None:
    status = _manifest_path_security(value, root)
    if status != "ok":
        raise ValueError(f"path_traversal: {field_name}: {status}")


def _resolve_manifest_path(value: str, root: Path) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    candidate = (root / path).expanduser()
    if candidate.exists():
        return candidate
    root_resolved = root.expanduser().resolve(strict=False)
    existing = path.resolve(strict=False)
    if path.exists():
        try:
            existing.relative_to(root_resolved)
        except ValueError:
            return candidate
        return path
    return candidate
