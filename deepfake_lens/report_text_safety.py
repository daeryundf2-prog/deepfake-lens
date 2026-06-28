from __future__ import annotations

import re
from typing import Final

FORBIDDEN_REPORT_TERMS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile("legal certainty", re.IGNORECASE), "legal assessment"),
    (re.compile("authentic", re.IGNORECASE), "origin-claim"),
    (re.compile("confirmed", re.IGNORECASE), "stated"),
)


def neutralize_forbidden_report_terms(text: str) -> str:
    neutralized = text
    for pattern, replacement in FORBIDDEN_REPORT_TERMS:
        neutralized = pattern.sub(replacement, neutralized)
    return neutralized
