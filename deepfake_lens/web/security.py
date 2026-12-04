from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

from .errors import WebErrorPayload, web_error


MUTATING_ENDPOINTS = frozenset(
    {"/api/scan", "/api/compare", "/api/plan", "/api/merge", "/api/temporal", "/api/job/start", "/api/job/cancel"}
)
TOKEN_FIELDS = frozenset({"_token", "csrf_token", "session_token", "token"})
PATH_FIELDS = frozenset(
    {
        "cache",
        "cache_dir",
        "chunk_dir",
        "folder",
        "fusion_profile",
        "hash_db",
        "heatmap_dir",
        "model_path",
        "out",
        "path",
        "path_list",
        "progress_dir",
        "progress_jsonl",
        "report",
        "reports",
        "result_dir",
        "save_path",
        "scan_json",
    }
)


def token_from_body(payload: dict[str, object]) -> str:
    for field in TOKEN_FIELDS:
        value = payload.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def payload_to_query(payload: dict[str, object]) -> str:
    pairs: list[tuple[str, str]] = []
    for key, value in payload.items():
        if key in TOKEN_FIELDS or value is None:
            continue
        if isinstance(value, list):
            pairs.extend((key, str(item)) for item in value if item is not None)
        elif isinstance(value, bool):
            pairs.append((key, "true" if value else "false"))
        else:
            pairs.append((key, str(value)))
    return urlencode(pairs)


def path_violation(payload: dict[str, object], *, default_folder: Path | None, cwd: Path | None = None) -> WebErrorPayload | None:
    roots = _allowed_roots(default_folder=default_folder, cwd=cwd or Path.cwd())
    selected_folder = _selected_folder(payload, default_folder=default_folder)
    if selected_folder is not None and not _is_within_any(selected_folder, roots):
        return web_error(
            "path_not_allowed",
            "Path must stay inside the selected local folder or repository workspace.",
            {
                "allowed_roots": [str(root) for root in roots],
                "field": "folder",
                "path": str(selected_folder),
            },
        )
    scoped_roots = _scoped_roots(roots, selected_folder)
    for field in sorted(PATH_FIELDS):
        for raw_value in _path_values(payload.get(field)):
            candidate = Path(raw_value).expanduser()
            if field == "folder":
                continue
            if not _is_within_any(candidate.resolve(strict=False), scoped_roots):
                return web_error(
                    "path_not_allowed",
                    "Path must stay inside the selected local folder or repository workspace.",
                    {
                        "allowed_roots": [str(root) for root in scoped_roots],
                        "field": field,
                        "path": str(candidate),
                    },
                )
    return None


def _allowed_roots(*, default_folder: Path | None, cwd: Path) -> tuple[Path, ...]:
    roots = [cwd.resolve(strict=False)]
    if default_folder is not None:
        roots.append(default_folder.expanduser().resolve(strict=False))
    return tuple(dict.fromkeys(roots))


def _selected_folder(payload: dict[str, object], *, default_folder: Path | None) -> Path | None:
    folder = payload.get("folder")
    selected = Path(folder).expanduser() if isinstance(folder, str) and folder.strip() else default_folder
    return selected.resolve(strict=False) if selected is not None else None


def _scoped_roots(roots: tuple[Path, ...], selected_folder: Path | None) -> tuple[Path, ...]:
    if selected_folder is None:
        return roots
    return tuple(dict.fromkeys((*roots, selected_folder)))


def _path_values(value: object) -> list[str]:
    if isinstance(value, list):
        values: list[str] = []
        for item in value:
            values.extend(_path_values(item))
        return values
    if not isinstance(value, str):
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _is_within_any(path: Path, roots: tuple[Path, ...]) -> bool:
    return any(_is_within(path, root) for root in roots)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
