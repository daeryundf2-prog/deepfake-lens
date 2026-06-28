from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from .json_types import JsonObject, float_value, int_value, object_rows, object_value, string_list


W7_SOURCE_ATTRIBUTION_VERSION: Final = "deepfake-lens-w7-source-attribution-gate-v1"
W7_SOURCE_HINT_WORDING: Final = (
    "model-supported source hint only; exact generator naming is disabled until W7 held-out "
    "source-family and open-set unknown rejection gates pass with documented false attribution risk."
)
W7_LEVEL_THRESHOLDS: Final[dict[str, JsonObject]] = {
    "L3": {
        "min_samples_per_known_source": 50,
        "min_macro_f1": 0.75,
        "max_open_set_false_attribution_rate": 0.10,
    },
    "L4": {
        "min_samples_per_known_source": 200,
        "min_macro_f1": 0.90,
        "max_open_set_false_attribution_rate": 0.03,
    },
}


def build_w7_source_attribution_gate(source_eval: JsonObject) -> JsonObject:
    per_source_counts = _per_source_sample_counts(source_eval)
    macro_f1 = _metric(source_eval, "macro_f1")
    false_attribution_rate = _open_set_false_attribution_rate(source_eval)
    unknown_samples = _open_set_unknown_samples(source_eval)
    open_set_gate = object_value(source_eval.get("open_set_gate"))
    levels = {
        level: _level_gate(
            level,
            thresholds=thresholds,
            per_source_counts=per_source_counts,
            macro_f1=macro_f1,
            unknown_samples=unknown_samples,
            false_attribution_rate=false_attribution_rate,
            open_set_gate=open_set_gate,
        )
        for level, thresholds in W7_LEVEL_THRESHOLDS.items()
    }
    best_allowed_level = _best_allowed_level(levels)
    blockers = _top_blockers(levels, best_allowed_level)
    source_allowed = best_allowed_level in {"L3", "L4"}
    return {
        "version": W7_SOURCE_ATTRIBUTION_VERSION,
        "levels": levels,
        "best_allowed_level": best_allowed_level,
        "source_attribution_allowed": source_allowed,
        "exact_generator_naming_allowed": source_allowed,
        "per_known_source_samples": per_source_counts,
        "min_known_source_samples": min(per_source_counts.values()) if per_source_counts else 0,
        "macro_f1": macro_f1,
        "open_set_false_attribution_rate": false_attribution_rate,
        "unknown_false_attribution_risk": false_attribution_rate,
        "open_set_unknown_samples": unknown_samples,
        "open_set_gate_passed": _open_set_gate_passed(open_set_gate, unknown_samples=unknown_samples),
        "blockers": blockers,
        "wording": "W7 source attribution allowed as a model-supported source estimate."
        if source_allowed
        else W7_SOURCE_HINT_WORDING,
    }


def apply_w7_to_heldout_claim_gate(heldout_gate: JsonObject, w7_gate: JsonObject) -> JsonObject:
    if bool(w7_gate.get("exact_generator_naming_allowed", False)):
        return {
            **heldout_gate,
            "w7_source_attribution_gate": w7_gate,
            "exact_generator_naming_allowed": True,
        }
    blockers = _dedupe([*string_list(heldout_gate.get("blockers")), *string_list(w7_gate.get("blockers"))])
    return {
        **heldout_gate,
        "source_attribution_allowed": False,
        "exact_generator_naming_allowed": False,
        "max_allowed_claim": "source_hint",
        "claim_wording": W7_SOURCE_HINT_WORDING,
        "blockers": blockers,
        "w7_source_attribution_gate": w7_gate,
    }


def _level_gate(
    level: str,
    *,
    thresholds: Mapping[str, object],
    per_source_counts: dict[str, int],
    macro_f1: float | None,
    unknown_samples: int,
    false_attribution_rate: float | None,
    open_set_gate: JsonObject,
) -> JsonObject:
    min_samples = int_value(thresholds.get("min_samples_per_known_source"))
    min_macro_f1 = float_value(thresholds.get("min_macro_f1"))
    max_false_attribution = float_value(thresholds.get("max_open_set_false_attribution_rate"))
    blockers: list[str] = []
    if not per_source_counts:
        blockers.append("w7_known_source_samples_missing")
    elif min(per_source_counts.values()) < min_samples:
        blockers.append(f"w7_{level.lower()}_known_source_samples_below_{min_samples}")
    if macro_f1 is None:
        blockers.append("w7_macro_f1_missing")
    elif macro_f1 < min_macro_f1:
        blockers.append(f"w7_{level.lower()}_macro_f1_below_{min_macro_f1:.2f}")
    if unknown_samples <= 0:
        blockers.append("w7_open_set_unknown_samples_missing")
    if false_attribution_rate is None:
        blockers.append("w7_open_set_false_attribution_rate_missing")
    elif false_attribution_rate > max_false_attribution:
        blockers.append(f"w7_{level.lower()}_open_set_false_attribution_rate_above_{max_false_attribution:.2f}")
    if not _open_set_gate_passed(open_set_gate, unknown_samples=unknown_samples):
        blockers.extend(f"w7_open_set_gate_{blocker}" for blocker in string_list(open_set_gate.get("blockers")))
        if not blockers or all(not blocker.startswith("w7_open_set_gate_") for blocker in blockers):
            blockers.append("w7_open_set_gate_not_passed")
    return {
        "level": level,
        "passed": not blockers,
        "thresholds": thresholds,
        "observed": {
            "min_known_source_samples": min(per_source_counts.values()) if per_source_counts else 0,
            "macro_f1": macro_f1,
            "open_set_unknown_samples": unknown_samples,
            "open_set_false_attribution_rate": false_attribution_rate,
        },
        "blockers": _dedupe(blockers),
    }


def _per_source_sample_counts(source_eval: JsonObject) -> dict[str, int]:
    per_source = object_value(source_eval.get("per_source"))
    declared_sources = sorted(string_list(source_eval.get("known_sources")))
    if declared_sources:
        row_counts = {
            str(row.get("source")): int_value(row.get("samples"))
            for row in object_rows(source_eval.get("per_known_source_samples"))
            if row.get("source")
        }
        return {
            source: int_value(object_value(per_source.get(source)).get("samples", row_counts.get(source, 0)))
            for source in declared_sources
        }
    return {}


def _metric(source_eval: JsonObject, key: str) -> float | None:
    metrics = object_value(source_eval.get("metrics"))
    for value in (metrics.get(key), source_eval.get(key)):
        if value is not None and value != "":
            return float_value(value)
    return None


def _open_set_false_attribution_rate(source_eval: JsonObject) -> float | None:
    open_set = object_value(source_eval.get("open_set"))
    metrics = object_value(source_eval.get("metrics"))
    for value in (
        metrics.get("open_set_false_attribution_rate"),
        open_set.get("false_attribution_rate"),
        source_eval.get("open_set_false_attribution_rate"),
    ):
        if value is not None and value != "":
            return float_value(value)
    return None


def _open_set_unknown_samples(source_eval: JsonObject) -> int:
    open_set = object_value(source_eval.get("open_set"))
    for value in (open_set.get("unseen_samples"), source_eval.get("open_set_unknown_samples")):
        samples = int_value(value)
        if samples > 0:
            return samples
    return 0


def _open_set_gate_passed(open_set_gate: JsonObject, *, unknown_samples: int) -> bool:
    if not open_set_gate:
        return False
    return bool(open_set_gate.get("passed", False)) and unknown_samples > 0


def _best_allowed_level(levels: Mapping[str, object]) -> str:
    if bool(object_value(levels.get("L4")).get("passed", False)):
        return "L4"
    if bool(object_value(levels.get("L3")).get("passed", False)):
        return "L3"
    return "source_hint"


def _top_blockers(levels: Mapping[str, object], best_allowed_level: str) -> list[str]:
    if best_allowed_level == "source_hint":
        return string_list(object_value(levels.get("L3")).get("blockers"))
    if best_allowed_level == "L3":
        return string_list(object_value(levels.get("L4")).get("blockers"))
    return []


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped
