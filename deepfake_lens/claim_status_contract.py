from __future__ import annotations

# Compatibility shim: preserve the legacy import path after the T7 package move.
from .claim_policy.status_contract import (
    FORBIDDEN_CLAIM_PATTERN,
    FORBIDDEN_CLAIM_PHRASES,
    FORBIDDEN_CLAIM_RG_PATTERN,
    FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES,
    REQUIRED_STATUS_TOKENS,
    STATUS_LABELS,
    STATUS_TOKENS,
    StatusLabelMap,
)

__all__ = [
    "FORBIDDEN_CLAIM_PATTERN",
    "FORBIDDEN_CLAIM_PHRASES",
    "FORBIDDEN_CLAIM_RG_PATTERN",
    "FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES",
    "REQUIRED_STATUS_TOKENS",
    "STATUS_LABELS",
    "STATUS_TOKENS",
    "StatusLabelMap",
]
