from __future__ import annotations

from .cli_shared import *

def _pixel_score_text(item: ScanItem) -> str:
    pixel = item.result.pixel_analysis if item.result else None
    if not pixel:
        return "-"
    if not pixel.available:
        return "n/a"
    return str(pixel.score)


def _pixel_top_experts(pixel) -> str:
    active = [expert for expert in pixel.experts if expert.available and expert.score >= 45]
    return ";".join(expert.name for expert in sorted(active, key=lambda expert: expert.score, reverse=True)[:5])


def _parse_split_ratios(value: str) -> tuple[float, float, float]:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("--split-ratios must be train,val,test")
    try:
        train, val, test = (float(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--split-ratios values must be numbers") from exc
    if train < 0 or val < 0 or test < 0 or train + val + test <= 0:
        raise argparse.ArgumentTypeError("--split-ratios must be non-negative and sum to more than zero")
    return train, val, test


def _parse_csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _attach_profile_check_observable(payload: dict[str, object], profile_check: dict[str, object]) -> None:
    for key in PROFILE_CHECK_OBSERVABLE_FIELDS:
        if key in profile_check:
            payload[key] = profile_check[key]
    if "executed_any" not in profile_check:
        components = object_list(profile_check.get("components"))
        payload["executed_any"] = any(bool(object_value(component).get("executed")) for component in components)


def _parse_int_csv(value: str) -> list[int]:
    values = []
    for part in _parse_csv(value):
        try:
            parsed = int(part)
        except ValueError as exc:
            raise argparse.ArgumentTypeError("worker counts must be integers") from exc
        if parsed < 1:
            raise argparse.ArgumentTypeError("worker counts must be at least 1")
        values.append(parsed)
    return values


def _perf_summary(path: Path, payload: dict[str, object]) -> dict[str, object]:
    if payload.get("version") == "performance-matrix-v1":
        rows = object_list(payload.get("rows"))
        return {"out": str(path), "rows": len(rows), "best": rows[0] if rows else None}
    return {"out": str(path), "files_per_second": payload["files_per_second"], "summary": payload["summary"]}
