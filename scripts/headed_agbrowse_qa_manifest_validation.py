from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _manifest_paths(rows: object) -> set[str]:
    if not isinstance(rows, list):
        return set()
    return {
        str(row["path"])
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("path"), str)
    }


def _manifest_schema_failures(rows: list[object]) -> list[str]:
    failures: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            failures.append("manifest-row-schema")
            continue
        relative = row.get("path")
        size = row.get("bytes")
        digest = row.get("sha256")
        if not isinstance(relative, str):
            failures.append("manifest-row-schema")
            continue
        if relative in seen:
            failures.append(f"manifest-duplicate-path:{relative}")
        seen.add(relative)
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            failures.append(f"manifest-bytes-schema:{relative}")
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            failures.append(f"manifest-sha256-schema:{relative}")
    return failures


def _manifest_integrity_failures(
    evidence_dir: Path, rows: list[object]
) -> list[str]:
    failures: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            failures.append("manifest-row-schema")
            continue
        relative = str(row["path"])
        path = evidence_dir / relative
        if not path.is_file() or path.is_symlink():
            continue
        if row.get("bytes") != path.stat().st_size:
            failures.append(f"manifest-size-mismatch:{relative}")
        if row.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest():
            failures.append(f"manifest-sha256-mismatch:{relative}")
    return failures


def _done_claim_coherence_failures(
    claim: dict[str, object],
    cleanup: dict[str, object],
    viewports: tuple[tuple[int, int], ...],
) -> list[str]:
    failures: list[str] = []
    if claim.get("passed") is not True:
        failures.append("done-claim-not-passed")
    evidence = claim.get("evidenceValidation")
    if not isinstance(evidence, dict) or evidence.get("passed") is not True:
        failures.append("done-claim-evidence-not-passed")
    embedded_cleanup = claim.get("cleanup")
    if cleanup.get("passed") is not True:
        failures.append("cleanup-receipt-not-passed")
    if embedded_cleanup != cleanup:
        failures.append("done-claim-cleanup-mismatch")
    verdicts = claim.get("viewports")
    expected_viewports = {f"{width}x{height}" for width, height in viewports}
    if not isinstance(verdicts, dict) or set(verdicts) != expected_viewports:
        failures.append("done-claim-viewport-set-mismatch")
        return failures
    for viewport in sorted(expected_viewports):
        verdict = verdicts.get(viewport)
        if not isinstance(verdict, dict) or verdict.get("passed") is not True:
            failures.append(f"done-claim-viewport-not-passed:{viewport}")
    return failures


def _json_object(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(path)
    return {str(key): item for key, item in value.items()}


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
