from __future__ import annotations

from typing import TypeAlias, TypedDict

from ..json_types import JsonObject


class WebErrorMetadata(TypedDict, total=False):
    allowed_roots: list[str]
    detail: str
    field: str
    method: str
    required_method: str
    reason: str
    path: str


class WebErrorPayload(WebErrorMetadata):
    error: str
    message: str


WebPayload: TypeAlias = JsonObject | WebErrorPayload


def web_error(
    code: str,
    message: str,
    metadata: WebErrorMetadata | None = None,
) -> WebErrorPayload:
    if metadata:
        return {"error": code, "message": message, **metadata}
    return {"error": code, "message": message}
