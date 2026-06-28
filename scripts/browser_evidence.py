#!/usr/bin/env python3
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeGuard


CONSOLE_ERROR_TOKENS: Final = ("error", "exception", "traceback")
CONSOLE_NO_OUTPUT_PHRASE: Final = "(no console output captured)"
CONSOLE_RULE: Final = (
    "lowercase console text must not contain error, exception, or traceback, "
    "except exact no-output phrase '(no console output captured)'"
)
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True, slots=True)
class CandidatePaths:
    name: str
    layout: Path
    console: Path
    snapshot: Path
    screenshot: Path

    def artifacts(self) -> dict[str, str]:
        return {
            "layout": str(self.layout),
            "console": str(self.console),
            "snapshot": str(self.snapshot),
            "screenshot": str(self.screenshot),
        }

    def artifact_paths(self) -> dict[str, Path]:
        return {
            "layout": self.layout,
            "console": self.console,
            "snapshot": self.snapshot,
            "screenshot": self.screenshot,
        }


@dataclass(frozen=True, slots=True)
class LayoutValidation:
    valid: bool
    semantic: dict[str, bool]
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ConsoleValidation:
    valid: bool
    rule: str
    reasons: tuple[str, ...]


def browser_evidence_status(browser_dir: Path) -> dict[str, object]:
    width_statuses = {str(width): browser_width_status(browser_dir, width) for width in (375, 768, 1280)}
    checked = browser_dir.exists()
    valid = checked and all(bool(status.get("valid")) for status in width_statuses.values())
    return {
        "checked": checked,
        "present": valid,
        "valid": valid,
        "source": str(browser_dir),
        "widths": width_statuses,
    }


def browser_width_status(browser_dir: Path, width: int) -> dict[str, object]:
    candidate_statuses = [candidate_status(paths, width) for paths in candidate_path_sets(browser_dir, width)]
    selected = first_selected_candidate(candidate_statuses)
    valid = bool(selected.get("valid"))
    return {
        "present": valid,
        "valid": valid,
        "missing": selected.get("missing", []),
        "artifacts": selected.get("artifacts", {}),
        "semantic": selected.get("semantic", {}),
        "console": selected.get("console", {}),
        "screenshot": selected.get("screenshot", {}),
        "selected": selected.get("name", ""),
        "selected_artifact_path": selected.get("artifacts", {}).get("layout", ""),
        "candidates": candidate_statuses,
    }


def candidate_path_sets(browser_dir: Path, width: int) -> tuple[CandidatePaths, ...]:
    return (
        CandidatePaths(
            name="final",
            layout=browser_dir / f"final-{width}-layout.json",
            console=browser_dir / f"final-{width}-console.txt",
            snapshot=browser_dir / f"final-{width}-snapshot.txt",
            screenshot=browser_dir / f"final-{width}.png",
        ),
        CandidatePaths(
            name="remediation",
            layout=browser_dir / f"remediation-layout-{width}.json",
            console=browser_dir / f"remediation-console-{width}.txt",
            snapshot=browser_dir / f"remediation-snapshot-{width}.txt",
            screenshot=browser_dir / f"remediation-screenshot-{width}.png",
        ),
        CandidatePaths(
            name="initial",
            layout=browser_dir / f"layout-{width}.json",
            console=browser_dir / f"console-{width}.txt",
            snapshot=browser_dir / f"snapshot-{width}.txt",
            screenshot=browser_dir / f"screenshot-{width}.png",
        ),
    )


def candidate_status(paths: CandidatePaths, width: int) -> dict[str, object]:
    missing = [
        name
        for name, path in paths.artifact_paths().items()
        if name != "screenshot" and not path_has_content(path)
    ]
    layout = validate_layout_file(paths.layout, width)
    console = validate_console_file(paths.console)
    screenshot_valid = validate_png_file(paths.screenshot)
    reasons = [f"{name} artifact missing or empty" for name in missing]
    reasons.extend(layout.reasons)
    reasons.extend(console.reasons)
    if not screenshot_valid:
        reasons.append("screenshot PNG is missing, empty, or invalid")
    valid = not reasons
    return {
        "name": paths.name,
        "valid": valid,
        "missing": missing,
        "artifacts": paths.artifacts(),
        "semantic": layout.semantic,
        "console": {"valid": console.valid, "rule": console.rule},
        "screenshot": {"valid_png": screenshot_valid},
        "reasons": reasons,
    }


def validate_layout_file(path: Path, width: int) -> LayoutValidation:
    semantic = default_semantic()
    if not path_has_content(path):
        return LayoutValidation(valid=False, semantic=semantic, reasons=("layout file missing or empty",))
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return LayoutValidation(valid=False, semantic=semantic, reasons=(f"layout JSON malformed: {exc.msg}",))
    if not is_json_object(payload):
        return LayoutValidation(valid=False, semantic=semantic, reasons=("layout JSON is not an object",))
    semantic["json_object"] = True
    return validate_layout_payload(payload, width, semantic)


def validate_layout_payload(payload: dict[object, object], width: int, semantic: dict[str, bool]) -> LayoutValidation:
    reasons: list[str] = []
    ok_value = payload.get("ok")
    semantic["ok_field_passed"] = "ok" not in payload or ok_value is True
    semantic["no_horizontal_overflow"] = payload.get("horizontalOverflow") is not True
    semantic["required_flow_visible"] = payload.get("requiredFlowVisible") is True
    semantic["forbidden_visible_clear"] = forbidden_visible_clear(payload)
    primary = payload.get("primaryCta")
    primary_required = width <= 375
    semantic["primary_cta_required"] = primary_required
    semantic["primary_cta_present"] = is_json_object(primary)
    semantic["primary_cta_visible"] = not primary_required
    semantic["primary_cta_enabled"] = not primary_required
    if is_json_object(primary):
        semantic["primary_cta_visible"] = primary.get("visible") is True
        semantic["primary_cta_enabled"] = primary.get("disabled") is False
    if not semantic["ok_field_passed"]:
        reasons.append("layout ok field is false")
    if not semantic["no_horizontal_overflow"]:
        reasons.append("layout has horizontal overflow")
    if not semantic["required_flow_visible"]:
        reasons.append("required flow is not visible")
    if primary_required and not semantic["primary_cta_present"]:
        reasons.append("primary CTA is required for narrow width")
    if semantic["primary_cta_present"] and not semantic["primary_cta_visible"]:
        reasons.append("primary CTA visible is not true")
    if semantic["primary_cta_present"] and not semantic["primary_cta_enabled"]:
        reasons.append("primary CTA disabled is not false")
    if not semantic["forbidden_visible_clear"]:
        reasons.append("forbiddenVisible is non-empty or invalid")
    return LayoutValidation(valid=not reasons, semantic=semantic, reasons=tuple(reasons))


def validate_console_file(path: Path) -> ConsoleValidation:
    if not path_has_content(path):
        return ConsoleValidation(valid=False, rule=CONSOLE_RULE, reasons=("console file missing or empty",))
    text = path.read_text(encoding="utf-8").strip().lower()
    if text == CONSOLE_NO_OUTPUT_PHRASE:
        return ConsoleValidation(valid=True, rule=CONSOLE_RULE, reasons=())
    if any(token in text for token in CONSOLE_ERROR_TOKENS):
        return ConsoleValidation(valid=False, rule=CONSOLE_RULE, reasons=("console contains error token",))
    return ConsoleValidation(valid=True, rule=CONSOLE_RULE, reasons=())


def first_selected_candidate(candidates: list[dict[str, object]]) -> dict[str, object]:
    for candidate in candidates:
        if bool(candidate.get("valid")):
            return candidate
    for candidate in candidates:
        if any(path_has_content(Path(path)) for path in string_values(candidate.get("artifacts"))):
            return candidate
    return candidates[0] if candidates else {}


def default_semantic() -> dict[str, bool]:
    return {
        "json_object": False,
        "ok_field_passed": False,
        "no_horizontal_overflow": False,
        "required_flow_visible": False,
        "primary_cta_required": False,
        "primary_cta_present": False,
        "primary_cta_visible": False,
        "primary_cta_enabled": False,
        "forbidden_visible_clear": False,
    }


def forbidden_visible_clear(payload: dict[object, object]) -> bool:
    if "forbiddenVisible" not in payload:
        return True
    forbidden_visible = payload.get("forbiddenVisible")
    return isinstance(forbidden_visible, list) and not forbidden_visible


def path_has_content(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def validate_png_file(path: Path) -> bool:
    if not path_has_content(path):
        return False
    with path.open("rb") as png:
        return png.read(len(PNG_SIGNATURE)) == PNG_SIGNATURE


def string_values(value: object) -> tuple[str, ...]:
    if not is_json_object(value):
        return ()
    return tuple(item for item in value.values() if isinstance(item, str))


def is_json_object(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)
