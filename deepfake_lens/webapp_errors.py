from __future__ import annotations

# Compatibility shim: preserve the legacy import path after the T7 package move.
from .web.errors import WebErrorPayload, WebPayload, web_error

__all__ = ["WebErrorPayload", "WebPayload", "web_error"]
