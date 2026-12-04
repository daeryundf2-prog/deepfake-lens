from __future__ import annotations

from typing import Final, TypeAlias

from .claim_status_contract import STATUS_LABELS as STATUS_LABELS
from .webapp_i18n_messages_en import MESSAGES_EN
from .webapp_i18n_messages_ko import MESSAGES_KO

LabelMap: TypeAlias = dict[str, dict[str, str]]


MESSAGES: Final[LabelMap] = {"en": MESSAGES_EN, "ko": MESSAGES_KO}

RISK_FILTER_OPTIONS: Final[LabelMap] = {
    "en": {
        "all": "all risks",
        "high": "high",
        "medium": "medium",
        "unknown": "unknown",
        "low": "low",
    },
    "ko": {
        "all": "전체 위험",
        "high": "높음",
        "medium": "주의",
        "unknown": "판단 어려움",
        "low": "낮음",
    },
}

RISK_FILTER_VALUES: Final[dict[str, str]] = {
    "all": "",
    "high": "높음",
    "medium": "주의",
    "unknown": "판단 어려움",
    "low": "낮음",
}
