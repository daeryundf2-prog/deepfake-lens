from __future__ import annotations

# Compatibility shim: preserve the legacy import path after the T7 package move.
from .web.security import (
    MUTATING_ENDPOINTS,
    PATH_FIELDS,
    TOKEN_FIELDS,
    _allowed_roots,
    _is_within,
    _is_within_any,
    _path_values,
    _scoped_roots,
    _selected_folder,
    path_violation,
    payload_to_query,
    token_from_body,
)

__all__ = [
    "MUTATING_ENDPOINTS",
    "PATH_FIELDS",
    "TOKEN_FIELDS",
    "_allowed_roots",
    "_is_within",
    "_is_within_any",
    "_path_values",
    "_scoped_roots",
    "_selected_folder",
    "path_violation",
    "payload_to_query",
    "token_from_body",
]
