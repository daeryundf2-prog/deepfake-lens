from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class FusionProfile:
    version: str
    weights: dict[str, float]
    threshold: int
    unknown_below: int = 8

    def to_json(self) -> dict[str, object]:
        return asdict(self)
