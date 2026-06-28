from __future__ import annotations

from collections.abc import Iterable
from typing import TypeGuard


JsonObject = dict[str, object]
JsonArray = list[object]
RawObject = dict[object, object]


def object_value(value: object) -> JsonObject:
    if not _is_raw_object(value):
        return {}
    return {str(key): item for key, item in value.items()}


def object_list(value: object) -> JsonArray:
    if not _is_json_array(value):
        return []
    return list(value)


def object_rows(value: object) -> list[JsonObject]:
    return [object_value(item) for item in object_list(value) if _is_raw_object(item)]


def string_list(value: object) -> list[str]:
    return [item for item in object_list(value) if isinstance(item, str)]


def object_items(value: object) -> tuple[tuple[str, object], ...]:
    return tuple(object_value(value).items())


def int_value(value: object, *, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return default
    return default


def float_value(value: object, *, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def first_object(values: Iterable[object]) -> JsonObject:
    for value in values:
        payload = object_value(value)
        if payload:
            return payload
    return {}


def _is_raw_object(value: object) -> TypeGuard[RawObject]:
    return isinstance(value, dict)


def _is_json_array(value: object) -> TypeGuard[JsonArray]:
    return isinstance(value, list)
