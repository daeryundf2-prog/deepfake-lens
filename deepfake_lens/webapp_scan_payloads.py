from __future__ import annotations

# Compatibility shim: preserve the legacy import path after the T7 package move.
from .scan.web_payloads import _compare_payload, _plan_payload, _scan_payload

__all__ = ["_compare_payload", "_plan_payload", "_scan_payload"]
