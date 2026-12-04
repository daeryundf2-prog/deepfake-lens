from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Final

from scripts.headed_agbrowse_qa_evidence import JSON_ARTIFACTS, TEXT_ARTIFACTS
from scripts.headed_agbrowse_qa_input_binding import validate_capture_input_evidence
from scripts.headed_agbrowse_qa_manifest_validation import (
    _done_claim_coherence_failures,
)
from scripts.headed_agbrowse_qa_manifest_validation import (
    _manifest_integrity_failures,
)
from scripts.headed_agbrowse_qa_manifest_validation import (
    _manifest_paths,
)
from scripts.headed_agbrowse_qa_manifest_validation import (
    _manifest_schema_failures,
)
from scripts.headed_agbrowse_qa_manifest_validation import _json_object, _write_json


ROOT_ARTIFACTS: Final = (
    "commands.log",
    "interaction.log",
    "server.log",
    "agbrowse-start-headed.log",
    "agbrowse-stop.log",
    "owned-resources.json",
    "cleanup-receipt.md",
    "cleanup-receipt.json",
    "sample-scan-results.json",
    "DoneClaim.md",
    "DoneClaim.json",
)
VIEWPORT_ARTIFACTS: Final = (*TEXT_ARTIFACTS, *JSON_ARTIFACTS, "screenshot.png")
MANIFEST: Final = "manifest.json"
SOURCE_GLOBS: Final = (
    "deepfake_lens/*.py",
    "deepfake_lens/webapp*",
    "deepfake_lens/web/**/*.py",
    "deepfake_lens/scan/**/*.py",
    "deepfake_lens/reporting/**/*.py",
    "deepfake_lens/claim_policy/**/*.py",
    "scripts/headed_agbrowse_qa*.py",
    "scripts/headed_agbrowse_*.js",
    "scripts/headed_agbrowse_*.mjs",
    "docs/deepfake-lens-cli.md",
    "docs/deepfake-lens-quality-spec.md",
)
PRESERVED_HISTORICAL_ROOT_ARTIFACTS: Final = frozenset(
    {
        "baseline-dirty-state.txt",
        "baseline-test-red.txt",
        "debug-root-cause.md",
        "preflight.md",
        "t9-visual-review-baseline.json",
        "t9-visual-review-baseline.md",
        "verification.md",
        "visual-qa-review.md",
    }
)
PRESERVED_HISTORICAL_DIRECTORIES: Final = frozenset(
    {"baseline-failed", "static-checks"}
)


def current_run_paths(
    viewports: tuple[tuple[int, int], ...], *, include_manifest: bool = True
) -> tuple[str, ...]:
    paths: list[str] = list(ROOT_ARTIFACTS)
    for width, height in viewports:
        paths.extend(f"{width}x{height}/{name}" for name in VIEWPORT_ARTIFACTS)
    if include_manifest:
        paths.append(MANIFEST)
    return tuple(sorted(paths))


def reset_current_run_evidence(
    evidence_dir: Path, viewports: tuple[tuple[int, int], ...]
) -> None:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for width, height in viewports:
        viewport = evidence_dir / f"{width}x{height}"
        if viewport.is_symlink():
            raise OSError(f"refusing to reset symlinked viewport directory: {viewport}")
    for relative in current_run_paths(viewports):
        path = evidence_dir / relative
        if path.is_file() or path.is_symlink():
            path.unlink()
    for width, height in viewports:
        (evidence_dir / f"{width}x{height}").mkdir(parents=True, exist_ok=True)


def declare_done_claim_evidence(
    evidence_dir: Path, viewports: tuple[tuple[int, int], ...]
) -> None:
    path = evidence_dir / "DoneClaim.json"
    payload = _json_object(path)
    payload["declaredEvidence"] = list(current_run_paths(viewports))
    _write_json(path, payload)


def write_current_run_manifest(
    evidence_dir: Path,
    repo_root: Path,
    viewports: tuple[tuple[int, int], ...],
    *,
    capture_inputs: dict[str, object] | None = None,
) -> None:
    artifacts: list[dict[str, object]] = []
    for relative in current_run_paths(viewports, include_manifest=False):
        path = evidence_dir / relative
        if not path.is_file():
            continue
        artifacts.append(
            {
                "path": relative,
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    source_state = _source_state(repo_root)
    payload: dict[str, object] = {
        "version": "deepfake-lens-headed-agbrowse-manifest-v3",
        "manifest": MANIFEST,
        "runRoot": str(evidence_dir.resolve()),
        "repository": str(repo_root.resolve()),
        "artifacts": artifacts,
        "sourceState": source_state,
        "sourceStateSha256": _source_state_digest(source_state),
    }
    if capture_inputs is not None:
        payload["captureInputs"] = capture_inputs
    _write_json(evidence_dir / MANIFEST, payload)


def validate_current_run_bundle(
    evidence_dir: Path,
    viewports: tuple[tuple[int, int], ...],
    *,
    repo_root: Path | None = None,
) -> dict[str, object]:
    expected = set(current_run_paths(viewports))
    actual = _current_run_files(evidence_dir)
    failures = [f"missing:{path}" for path in sorted(expected - actual)]
    failures.extend(f"unexpected:{path}" for path in sorted(actual - expected))
    failures.extend(
        f"unexpected:{path}"
        for path in _unexpected_empty_directories(evidence_dir, viewports)
    )
    for relative in sorted(expected & actual):
        path = evidence_dir / relative
        if path.is_symlink():
            failures.append(f"symlink:{relative}")
            continue
        if not path.read_bytes():
            failures.append(f"empty:{relative}")
    try:
        manifest = _json_object(evidence_dir / MANIFEST)
        claim = _json_object(evidence_dir / "DoneClaim.json")
        cleanup = _json_object(evidence_dir / "cleanup-receipt.json")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError):
        failures.append("malformed:manifest-done-claim-or-cleanup")
        return {"passed": False, "failures": failures}
    declared = claim.get("declaredEvidence")
    if declared != sorted(expected):
        failures.append("done-claim-declaration-mismatch")
    rows = manifest.get("artifacts")
    manifest_paths = _manifest_paths(rows)
    expected_artifacts = expected - {MANIFEST}
    if manifest_paths != expected_artifacts:
        failures.append("manifest-path-set-mismatch")
    if isinstance(rows, list):
        failures.extend(_manifest_schema_failures(rows))
        failures.extend(_manifest_integrity_failures(evidence_dir, rows))
    else:
        failures.append("manifest-artifacts-schema")
    capture_inputs = manifest.get("captureInputs")
    if isinstance(capture_inputs, dict):
        failures.extend(
            validate_capture_input_evidence(
                {str(key): value for key, value in capture_inputs.items()}
            )
        )
    trusted_repo_root = (
        repo_root.resolve() if repo_root is not None else Path(__file__).resolve().parents[1]
    )
    failures.extend(_source_state_failures(manifest, trusted_repo_root))
    failures.extend(_done_claim_coherence_failures(claim, cleanup, viewports))
    return {"passed": not failures, "failures": failures}


def _source_state(repo_root: Path) -> list[dict[str, object]]:
    paths = {
        path
        for pattern in SOURCE_GLOBS
        for path in repo_root.glob(pattern)
        if path.is_file()
    }
    return [
        {
            "path": path.relative_to(repo_root).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path in sorted(paths)
    ]


def _source_state_digest(source_state: list[dict[str, object]]) -> str:
    encoded = json.dumps(
        source_state, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _source_state_failures(
    manifest: dict[str, object], trusted_repo_root: Path
) -> list[str]:
    repository = manifest.get("repository")
    recorded = manifest.get("sourceState")
    digest = manifest.get("sourceStateSha256")
    if not isinstance(repository, str) or not isinstance(recorded, list):
        return ["source-state-schema"]
    if Path(repository) != trusted_repo_root:
        return ["repository-mismatch"]
    if not all(isinstance(row, dict) for row in recorded):
        return ["source-state-schema"]
    normalized = [{str(key): value for key, value in row.items()} for row in recorded]
    if digest != _source_state_digest(normalized):
        return ["source-state-digest-mismatch"]
    if normalized != _source_state(trusted_repo_root):
        return ["source-state-mismatch"]
    return []


def _unexpected_empty_directories(
    evidence_dir: Path, viewports: tuple[tuple[int, int], ...]
) -> tuple[str, ...]:
    expected_viewports = {f"{width}x{height}" for width, height in viewports}
    unexpected: list[str] = []
    for path in evidence_dir.rglob("*"):
        if not path.is_dir() or path.is_symlink() or any(path.iterdir()):
            continue
        relative = path.relative_to(evidence_dir)
        if (
            relative.as_posix() in expected_viewports
            or relative.parts[0] in PRESERVED_HISTORICAL_DIRECTORIES
        ):
            continue
        unexpected.append(relative.as_posix())
    return tuple(sorted(unexpected))


def _current_run_files(evidence_dir: Path) -> set[str]:
    files: set[str] = set()
    for path in evidence_dir.rglob("*"):
        relative = path.relative_to(evidence_dir)
        root_name = relative.parts[0]
        history_root = evidence_dir / root_name
        if (
            root_name in PRESERVED_HISTORICAL_DIRECTORIES
            and history_root.is_dir()
            and not history_root.is_symlink()
        ):
            continue
        if len(relative.parts) == 1 and root_name in PRESERVED_HISTORICAL_ROOT_ARTIFACTS:
            continue
        if path.is_file() or path.is_symlink():
            files.add(relative.as_posix())
    return files
