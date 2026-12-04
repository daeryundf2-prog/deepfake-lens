from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Final

from scripts.headed_agbrowse_qa_artifacts import layout_failures
from scripts.headed_agbrowse_qa_artifacts import validate_language_state
from scripts.headed_agbrowse_qa_evidence_png import png_dimensions
from scripts.headed_agbrowse_qa_evidence_png import uniform_screenshot_scale
from scripts.headed_agbrowse_qa_types import QaCommandError


TEXT_ARTIFACTS: Final = (
    "resize.log",
    "snapshot.txt",
    "scan-wait.log",
    "snapshot-en.txt",
    "snapshot-ko.txt",
    "snapshot-interactive.txt",
    "console.txt",
)
JSON_ARTIFACTS: Final = (
    "viewport-emulation.json",
    "scan-wait.json",
    "scan-result.json",
    "language-en.json",
    "language-ko.json",
    "console.json",
    "layout.json",
    "screenshot-capture.json",
)
def copy_owned_screenshot(
    source: Path,
    browser_home: Path,
    destination: Path,
    width: int,
    height: int,
) -> dict[str, object]:
    owned_home = browser_home.resolve()
    candidate = (
        (owned_home / source).resolve()
        if not source.is_absolute()
        else source.resolve()
    )
    if not candidate.is_relative_to(owned_home) or not candidate.is_file():
        raise QaCommandError(f"screenshot is outside owned browser session: {source}")
    actual_width, actual_height = png_dimensions(candidate)
    screenshot_scale = uniform_screenshot_scale(
        actual_width, actual_height, width, height
    )
    if screenshot_scale is None:
        raise QaCommandError(
            f"screenshot dimensions {actual_width}x{actual_height} are not a uniform raster scale "
            f"of {width}x{height}"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    _ = shutil.copyfile(candidate, destination)
    return {
        "sourceRelativePath": candidate.relative_to(owned_home).as_posix(),
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "width": width,
        "height": height,
        "deviceScaleFactor": 1,
        "imageWidth": actual_width,
        "imageHeight": actual_height,
        "screenshotScaleFactor": screenshot_scale,
    }


def validate_language_evidence(
    evidence: dict[str, object], language: str
) -> tuple[str, ...]:
    return validate_language_state(evidence, language)


def validate_evidence_dir(
    evidence_dir: Path, viewports: tuple[tuple[int, int], ...]
) -> dict[str, object]:
    failures: list[str] = []
    languages = {"en": True, "ko": True}
    for width, height in viewports:
        name = f"{width}x{height}"
        viewport_dir = evidence_dir / name
        payloads = _load_required(viewport_dir, name, failures)
        if len(payloads) != len(JSON_ARTIFACTS):
            languages["en"] = False
            languages["ko"] = False
            continue
        _validate_payloads(payloads, viewport_dir, width, height, failures, languages)
    return {"passed": not failures, "failures": failures, "languageToggle": languages}


def _load_required(
    viewport_dir: Path, name: str, failures: list[str]
) -> dict[str, dict[str, object]]:
    payloads: dict[str, dict[str, object]] = {}
    for filename in TEXT_ARTIFACTS:
        path = viewport_dir / filename
        if not path.is_file() or not path.read_bytes():
            failures.append(f"{name}:missing-or-empty:{filename}")
    for filename in JSON_ARTIFACTS:
        path = viewport_dir / filename
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            failures.append(f"{name}:missing-or-malformed:{filename}")
            continue
        if not isinstance(value, dict):
            failures.append(f"{name}:not-json-object:{filename}")
            continue
        payloads[filename] = {str(key): item for key, item in value.items()}
    return payloads


def _validate_payloads(
    payloads: dict[str, dict[str, object]],
    viewport_dir: Path,
    width: int,
    height: int,
    failures: list[str],
    languages: dict[str, bool],
) -> None:
    name = viewport_dir.name
    emulation = payloads["viewport-emulation.json"]
    if (
        emulation.get("width") != width
        or emulation.get("height") != height
        or emulation.get("deviceScaleFactor") != 1
    ):
        failures.append(f"{name}:viewport-emulation-schema")
    wait = payloads["scan-wait.json"]
    if wait.get("terminal") != "complete" or not _positive_int(wait.get("rows")):
        failures.append(f"{name}:scan-wait-schema")
    scan = payloads["scan-result.json"]
    if not _positive_int(scan.get("candidateCount")) or not _positive_int(
        scan.get("rows")
    ):
        failures.append(f"{name}:scan-schema")
    for language in ("en", "ko"):
        language_failures = validate_language_evidence(
            payloads[f"language-{language}.json"], language
        )
        if language_failures:
            languages[language] = False
            failures.extend(f"{name}:{item}" for item in language_failures)
    console = payloads["console.json"]
    if (
        console.get("passed") is not True
        or console.get("errors") != []
        or console.get("unclassifiedErrors") != []
        or not isinstance(console.get("counts"), dict)
    ):
        failures.append(f"{name}:console-schema")
    layout = payloads["layout.json"]
    if layout.get("viewport") != {"width": width, "height": height}:
        failures.append(f"{name}:layout-viewport-schema")
    failures.extend(f"{name}:{item}" for item in layout_failures(layout))
    _validate_screenshot(
        viewport_dir, payloads["screenshot-capture.json"], width, height, failures
    )


def _validate_screenshot(
    viewport_dir: Path,
    capture: dict[str, object],
    width: int,
    height: int,
    failures: list[str],
) -> None:
    screenshot = viewport_dir / "screenshot.png"
    try:
        dimensions = png_dimensions(screenshot)
        digest = hashlib.sha256(screenshot.read_bytes()).hexdigest()
    except (OSError, QaCommandError):
        failures.append(f"{viewport_dir.name}:invalid-screenshot-png")
        return
    scale = capture.get("screenshotScaleFactor", 1)
    if not isinstance(scale, int) or isinstance(scale, bool) or scale < 1:
        failures.append(f"{viewport_dir.name}:screenshot-scale-schema")
        return
    if dimensions != (width * scale, height * scale):
        failures.append(f"{viewport_dir.name}:screenshot-dimensions")
    if (
        capture.get("sha256") != digest
        or capture.get("width") != width
        or capture.get("height") != height
        or capture.get("deviceScaleFactor") != 1
        or capture.get("imageWidth", width) != dimensions[0]
        or capture.get("imageHeight", height) != dimensions[1]
    ):
        failures.append(f"{viewport_dir.name}:screenshot-capture-schema")
    source = capture.get("sourceRelativePath")
    if (
        not isinstance(source, str)
        or not source
        or Path(source).is_absolute()
        or ".." in Path(source).parts
    ):
        failures.append(f"{viewport_dir.name}:screenshot-source-ownership")


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
