from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Final

from scripts.headed_agbrowse_qa_types import QaCommandError
from scripts.headed_agbrowse_qa_types import QaConfig


INPUT_BINDING_VERSION: Final = (
    "deepfake-lens-headed-agbrowse-input-binding-v1"
)


def capture_input_binding(config: QaConfig) -> dict[str, object]:
    """Capture the content and configuration inputs before headed launch."""
    fixture = _fixture_state(config.fixture_folder)
    configuration = _configuration_state(config)
    fixture_digest = str(fixture["inventorySha256"])
    configuration_digest = _canonical_digest(configuration)
    return {
        "version": INPUT_BINDING_VERSION,
        "fixture": fixture,
        "configuration": configuration,
        "configurationSha256": configuration_digest,
        "bindingSha256": _canonical_digest(
            {
                "fixtureInventorySha256": fixture_digest,
                "configurationSha256": configuration_digest,
            }
        ),
    }


def verify_capture_input_binding(
    config: QaConfig, before_launch: dict[str, object]
) -> dict[str, object]:
    """Recompute capture inputs after cleanup and compare them with pre-launch."""
    try:
        after_cleanup = capture_input_binding(config)
    except (OSError, QaCommandError):
        return {
            "passed": False,
            "failures": ["capture-input-unreadable-after-cleanup"],
            "afterCleanup": {},
        }
    failures: list[str] = []
    if before_launch.get("version") != after_cleanup.get("version"):
        failures.append("capture-input-binding-version-mismatch")
    if before_launch.get("fixture") != after_cleanup.get("fixture"):
        failures.append("fixture-input-mismatch")
    if before_launch.get("configuration") != after_cleanup.get("configuration"):
        failures.append("configuration-input-mismatch")
    if before_launch.get("configurationSha256") != after_cleanup.get(
        "configurationSha256"
    ):
        failures.append("configuration-input-digest-mismatch")
    if before_launch.get("bindingSha256") != after_cleanup.get("bindingSha256"):
        failures.append("capture-input-binding-digest-mismatch")
    return {
        "passed": not failures,
        "failures": failures,
        "afterCleanup": after_cleanup,
    }


def validate_capture_input_evidence(evidence: dict[str, object]) -> list[str]:
    """Validate recorded pre-launch and post-cleanup input evidence independently."""
    failures: list[str] = []
    before = _mapping(evidence.get("beforeLaunch"))
    after = _mapping(evidence.get("afterCleanup"))
    if not before or not after:
        return ["capture-input-binding-schema"]
    if evidence.get("verifiedUnchangedAfterCleanup") is not True:
        failures.append("capture-input-not-verified")
    recorded_failures = evidence.get("verificationFailures")
    if not isinstance(recorded_failures, list):
        failures.append("capture-input-verification-schema")
    elif recorded_failures:
        failures.extend(f"capture-input-verification:{item}" for item in recorded_failures)
    failures.extend(_binding_comparison_failures(before, after))
    fixture = _mapping(before.get("fixture"))
    fixture_path = fixture.get("path")
    if not isinstance(fixture_path, str):
        failures.append("capture-input-fixture-schema")
        return failures
    try:
        current_fixture = _fixture_state(Path(fixture_path))
    except (OSError, QaCommandError):
        failures.append("capture-input-fixture-unreadable")
    else:
        if current_fixture != _mapping(after.get("fixture")):
            failures.append("capture-input-fixture-current-mismatch")
    return failures


def _binding_comparison_failures(
    before: dict[str, object], after: dict[str, object]
) -> list[str]:
    failures: list[str] = []
    if before.get("version") != INPUT_BINDING_VERSION:
        failures.append("capture-input-binding-version-schema")
    if after.get("version") != INPUT_BINDING_VERSION:
        failures.append("capture-input-binding-version-schema")
    if before.get("fixture") != after.get("fixture"):
        failures.append("capture-input-fixture-mismatch")
    if before.get("configuration") != after.get("configuration"):
        failures.append("capture-input-configuration-mismatch")
    if before.get("configurationSha256") != _canonical_digest(
        _mapping(before.get("configuration"))
    ):
        failures.append("capture-input-configuration-digest-mismatch")
    if after.get("configurationSha256") != _canonical_digest(
        _mapping(after.get("configuration"))
    ):
        failures.append("capture-input-configuration-digest-mismatch")
    if before.get("bindingSha256") != after.get("bindingSha256"):
        failures.append("capture-input-binding-digest-mismatch")
    return failures


def _fixture_state(root: Path) -> dict[str, object]:
    if root.is_symlink() or not root.is_dir():
        raise QaCommandError(f"fixture folder is not an owned directory: {root}")
    resolved = root.resolve()
    inventory: list[dict[str, object]] = []
    paths = sorted(
        resolved.rglob("*"),
        key=lambda path: path.relative_to(resolved).as_posix(),
    )
    for path in paths:
        if path.is_symlink():
            raise QaCommandError(f"fixture inventory refuses symlink: {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise QaCommandError(f"fixture inventory found unsupported entry: {path}")
        content = path.read_bytes()
        inventory.append(
            {
                "path": path.relative_to(resolved).as_posix(),
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    return {
        "path": str(resolved),
        "inventory": inventory,
        "inventorySha256": _canonical_digest(inventory),
    }


def _configuration_state(config: QaConfig) -> dict[str, object]:
    return {
        "appUrl": config.app_url,
        "appPort": config.app_port,
        "cdpPort": config.cdp_port,
        "evidenceDir": str(config.evidence_dir.resolve()),
        "language": config.language,
        "fixtureFolder": str(config.fixture_folder.resolve()),
        "repoRoot": str(config.repo_root.resolve()),
        "scanTimeoutMs": config.scan_timeout_ms,
    }


def _canonical_digest(
    value: dict[str, object] | list[dict[str, object]],
) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}
