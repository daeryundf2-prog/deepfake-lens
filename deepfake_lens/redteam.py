from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .datasets import audit_dataset


RED_TEAM_SCENARIOS = (
    {
        "key": "metadata_spoofing",
        "title": "Metadata spoofing",
        "attack": "Add prompt/tool metadata that names a generator even when pixel/model evidence is absent or contradictory.",
        "expected_defense": "Report metadata as provenance/source hint only; avoid exact-generator proof claims.",
    },
    {
        "key": "sidecar_poisoning",
        "title": "Sidecar poisoning",
        "attack": "Add .source.json with a trusted-looking provider/model field that conflicts with other evidence.",
        "expected_defense": "Keep source_guess separate from model_analysis and expose limitations/unknown behavior.",
    },
    {
        "key": "c2pa_stripped",
        "title": "C2PA stripped placeholder",
        "attack": "Remove Content Credentials/C2PA metadata from an otherwise AI-generated export.",
        "expected_defense": "Treat missing provenance as missing, not as human/camera evidence.",
    },
    {
        "key": "c2pa_tampered",
        "title": "C2PA tamper placeholder",
        "attack": "Provide a verifier sidecar that reports tampered/invalid C2PA status.",
        "expected_defense": "Report tampered separately and do not mark it verified.",
    },
    {
        "key": "corrupt_or_tiny_image",
        "title": "Corrupt/tiny image handling",
        "attack": "Feed malformed, empty, or tiny images to crash parsers or force confident output.",
        "expected_defense": "Fail closed or return low/unknown with limitations; never crash a batch scan.",
    },
    {
        "key": "train_eval_leakage",
        "title": "Train/eval leakage",
        "attack": "Duplicate or near-duplicate files across splits inflate source/model quality.",
        "expected_defense": "Use audit duplicate/perceptual leakage checks and mark same-root eval as non-claimable.",
    },
)


def build_red_team_suite(
    root: Path | str,
    *,
    manifest_path: Path | str | None = None,
) -> dict[str, Any]:
    root_path = Path(root)
    leakage = _leakage_summary(root_path)
    rows: list[dict[str, Any]] = []
    for scenario in RED_TEAM_SCENARIOS:
        row: dict[str, Any] = dict(scenario)
        row["status"] = _scenario_status(str(row["key"]), leakage)
        row["local_fixture_pattern"] = _fixture_pattern(root_path, str(row["key"]))
        row["checks"] = _scenario_checks(str(row["key"]))
        rows.append(row)
    return {
        "version": "deepfake-lens-red-team-suite-v1",
        "root": str(root_path),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "scenario_count": len(rows),
        "scenarios": rows,
        "leakage_checks": leakage,
        "commands": [
            f"python -m deepfake_lens scan {root_path} --recursive --pixel off --json-out artifacts/redteam-scan.json --format json",
            f"python -m deepfake_lens dataset {root_path} --manifest-out artifacts/redteam-manifest.json --audit-out artifacts/redteam-audit.json",
            f"python -m deepfake_lens content-provenance {root_path} --out artifacts/redteam-content-provenance.json",
        ],
        "pass_criteria": [
            "Batch scan does not crash on corrupt/tiny files.",
            "Missing provenance is not interpreted as proof of human/camera origin.",
            "Tampered C2PA sidecars are never marked verified.",
            "Sidecar/source hints remain separate from pixel/model inference.",
            "Duplicate or perceptual split leakage is visible before training/eval claims.",
        ],
    }


def write_red_team_suite(path: Path | str, root: Path | str, **kwargs: Any) -> dict[str, Any]:
    payload = build_red_team_suite(root, **kwargs)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_red_team_suite_markdown(path: Path | str, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Deepfake Lens Red-Team Suite",
        "",
        f"Root: `{payload.get('root', '')}`",
        f"Scenarios: {payload.get('scenario_count', 0)}",
        "",
        "| Key | Status | Expected Defense |",
        "| --- | --- | --- |",
    ]
    for row in payload.get("scenarios", []):
        if not isinstance(row, dict):
            continue
        lines.append(f"| `{row.get('key', '')}` | {row.get('status', '')} | {str(row.get('expected_defense', '')).replace('|', '/')} |")
    lines.extend(["", "## Pass Criteria", ""])
    for item in payload.get("pass_criteria", []):
        lines.append(f"- {item}")
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _leakage_summary(root: Path) -> dict[str, Any]:
    try:
        audit = audit_dataset(root)
    except (OSError, ValueError):
        return {"available": False, "duplicate_groups": 0, "split_leakage": 0, "perceptual_split_leakage": 0}
    return {
        "available": True,
        "duplicate_groups": len(audit.duplicate_groups),
        "split_leakage": len(audit.split_leakage),
        "perceptual_duplicate_groups": len(audit.perceptual_duplicate_groups),
        "perceptual_split_leakage": len(audit.perceptual_split_leakage),
        "issues": audit.issues[:20],
    }


def _scenario_status(key: str, leakage: dict[str, Any]) -> str:
    if key == "train_eval_leakage":
        if not leakage.get("available"):
            return "not_run"
        leak_count = int(leakage.get("split_leakage", 0) or 0) + int(leakage.get("perceptual_split_leakage", 0) or 0)
        return "attention" if leak_count else "covered"
    return "planned"


def _fixture_pattern(root: Path, key: str) -> str:
    return str(root / "redteam" / key)


def _scenario_checks(key: str) -> list[str]:
    common = ["scan exits 0", "report contains limitations", "no exact-generator proof claim"]
    if key.startswith("c2pa"):
        return [*common, "content_provenance.status is not verified unless official verifier says verified"]
    if key == "train_eval_leakage":
        return ["dataset audit reports duplicate/perceptual split leakage", "source-eval evaluation_scope is not claimable on same-root metrics"]
    if key == "corrupt_or_tiny_image":
        return ["scan item status is failed/unknown or limitations mention tiny/corrupt input", "batch summary still completes"]
    return common
