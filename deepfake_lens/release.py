from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Mapping, cast

from .calibration_contract import calibration_status
from .datasets import validate_asset_inventory
from .release_commands import RELEASE_CHECK_COMMANDS


REQUIRED_GUIDE_FILES = [
    "docs/deepfake-lens-operator-guide.md",
    "docs/deepfake-lens-model-data-install-guide.md",
    "docs/deepfake-lens-benchmark-reproduction-guide.md",
    "docs/deepfake-lens-claim-guide.md",
    "docs/deepfake-lens-privacy-guide.md",
    "docs/deepfake-lens-support-matrix.md",
]

REQUIRED_RELEASE_FILES = [
    "pyproject.toml",
    ".github/workflows/deepfake-lens.yml",
    "docs/deepfake-lens-cli.md",
    *REQUIRED_GUIDE_FILES,
    "deepfake_lens/cli.py",
    "deepfake_lens/core.py",
    "deepfake_lens/detector_model.py",
    "deepfake_lens/tests/test_core.py",
    "deepfake_lens/fusion.py",
    "deepfake_lens/large_scan.py",
    "deepfake_lens/localization.py",
    "deepfake_lens/mixed.py",
    "deepfake_lens/perf.py",
    "deepfake_lens/temporal.py",
    "deepfake_lens/text.py",
    "deepfake_lens/review.py",
    "deepfake_lens/webapp.py",
    "experiments/README.md",
    "fixtures/deepfake-lens-sample/README.md",
]

def build_release_checklist(root: Path | str) -> dict[str, object]:
    root_path = Path(root)
    files = []
    for relative in REQUIRED_RELEASE_FILES:
        path = root_path / relative
        files.append({"path": relative, "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0})
    pyproject = (root_path / "pyproject.toml").read_text(encoding="utf-8") if (root_path / "pyproject.toml").exists() else ""
    missing_files = [item["path"] for item in files if not item["exists"]]
    entrypoint_present = 'deepfake-lens = "deepfake_lens.cli:main"' in pyproject
    package_metadata_current = 'name = "deepfake-lens"' in pyproject and "Local-first media evidence review CLI and web app for candidate signals" in pyproject
    benchmark_evidence = _model_benchmark_evidence(root_path)
    source_evidence = _source_attribution_evidence(root_path)
    benchmark_artifacts = _benchmark_artifact_checks(root_path)
    claim_strength_evidence = _claim_strength_evidence(root_path)
    profile_inventory_evidence = _profile_inventory_evidence(root_path)
    docs_evidence = _docs_evidence(root_path)
    security_privacy_evidence = _security_privacy_evidence(root_path)
    local_first = _local_first_dependency_evidence(root_path)
    ready_for_local_smoke = not missing_files and entrypoint_present and package_metadata_current
    ready_for_evidence_release = (
        bool(benchmark_artifacts["ready"])
        and bool(claim_strength_evidence["ready"])
        and bool(profile_inventory_evidence["ready"])
        and bool(docs_evidence["ready"])
        and bool(security_privacy_evidence["ready"])
        and bool(local_first["ready"])
    )
    ready_for_model_release = ready_for_evidence_release and bool(benchmark_evidence["ready"]) and bool(source_evidence["ready"])
    release_blockers = _release_blockers(
        missing_files=missing_files,
        entrypoint_present=entrypoint_present,
        package_metadata_current=package_metadata_current,
        benchmark_artifacts=benchmark_artifacts,
        claim_strength_evidence=claim_strength_evidence,
        profile_inventory_evidence=profile_inventory_evidence,
        docs_evidence=docs_evidence,
        security_privacy_evidence=security_privacy_evidence,
        local_first=local_first,
    )
    full_release_limitations = _full_release_limitations(benchmark_evidence, source_evidence)
    ready = ready_for_local_smoke and ready_for_model_release
    sample_ready = ready_for_local_smoke and ready_for_evidence_release and not release_blockers
    status = "ready" if ready else "sample_ready" if sample_ready else "blocked"
    return {
        "version": "deepfake-lens-release-check-v1",
        "ready": ready,
        "status": status,
        "sample_ready": sample_ready,
        "ready_for_local_smoke": ready_for_local_smoke,
        "ready_for_evidence_release": ready_for_evidence_release,
        "ready_for_model_release": ready_for_model_release,
        "ready_for_source_attribution": bool(source_evidence["ready"]),
        "ready_for_docs": bool(docs_evidence["ready"]),
        "ready_for_security_privacy": bool(security_privacy_evidence["ready"]),
        "ready_for_local_first": bool(local_first["ready"]),
        "files": files,
        "missing_files": missing_files,
        "commands": RELEASE_CHECK_COMMANDS,
        "entrypoint_present": entrypoint_present,
        "package_metadata_current": package_metadata_current,
        "model_benchmark_evidence": benchmark_evidence,
        "source_attribution_evidence": source_evidence,
        "benchmark_artifact_checks": benchmark_artifacts,
        "claim_strength_evidence": claim_strength_evidence,
        "profile_inventory_evidence": profile_inventory_evidence,
        "docs_evidence": docs_evidence,
        "security_privacy_evidence": security_privacy_evidence,
        "local_first_dependency_evidence": local_first,
        "release_blockers": release_blockers,
        "full_release_limitations": full_release_limitations,
        "notes": [
            "Run all commands before tagging a release.",
            "Do not publish pretrained weights until dataset license, model license, and calibration report are recorded.",
            "Keep scan/eval/train local-only by default.",
            "ready=false is expected until a benchmark artifact proves at least one real external/model-stack profile on held-out data.",
            "source attribution claims require a ready source model plus a non-resubstitution source-eval artifact.",
            "L3/L4 release language requires current claim-strength artifacts with SHA-256 evidence.",
            "Enabled profiles must remain inventory-complete with source URL, license, checksum, model card, and dataset card before release readiness can pass.",
            "status=sample_ready is acceptable for lightweight PR lanes; status=ready requires the full model benchmark and source-attribution evidence.",
        ],
    }


def write_release_checklist(root: Path | str, output_path: Path | str) -> dict[str, object]:
    payload = build_release_checklist(root)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_pipx_install_check(root: Path | str) -> dict[str, object]:
    pipx_path = shutil.which("pipx")
    return {
        "version": "pipx-install-check-v1",
        "root": str(Path(root)),
        "pipx_available": bool(pipx_path),
        "pipx_path": pipx_path or "",
        "commands": [
            "python -m pip install --upgrade pipx",
            "pipx install .",
            "deepfake-lens --help",
            "deepfake-lens scan fixtures/deepfake-lens-sample --recursive --format json",
        ],
        "notes": [
            "This check records the install path and commands; it does not publish the package.",
            "Run from a clean checkout before tagging a release.",
        ],
    }


def write_pipx_install_check(root: Path | str, output_path: Path | str) -> dict[str, object]:
    payload = build_pipx_install_check(root)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_release_bundle(root: Path | str, output_dir: Path | str) -> dict[str, object]:
    from .security import build_security_check

    root_path = Path(root)
    bundle = Path(output_dir)
    bundle.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "release_check": build_release_checklist(root_path),
        "pipx_check": build_pipx_install_check(root_path),
        "security_check": build_security_check(root_path),
    }
    files = []
    for name, payload in artifacts.items():
        path = bundle / f"{name}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        files.append({"name": name, "path": str(path), "size_bytes": path.stat().st_size})
    release_check = cast(dict[str, object], artifacts["release_check"]) if isinstance(artifacts["release_check"], dict) else {}
    security_check = cast(dict[str, object], artifacts["security_check"]) if isinstance(artifacts["security_check"], dict) else {}
    manifest: dict[str, object] = {
        "version": "release-artifact-bundle-v1",
        "root": str(root_path),
        "files": files,
        "ready": bool(release_check.get("ready")) and bool(security_check.get("passed")),
    }
    manifest_path = bundle / "bundle-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _model_benchmark_evidence(root: Path) -> dict[str, object]:
    candidates = [
        root / "artifacts" / "benchmark-suite.json",
        root / "artifacts" / "benchmark.json",
    ]
    evidence_rows = []
    for path in candidates:
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = payload.get("rows", []) if isinstance(payload, dict) else []
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            model_path = str(row.get("model_path", "") or "")
            if not model_path:
                continue
            gate = row.get("quality_gate", {}) if isinstance(row.get("quality_gate"), dict) else {}
            evidence_rows.append(
                {
                    "artifact": str(path),
                    "name": row.get("name", ""),
                    "model_path": model_path,
                    "samples": row.get("samples", 0),
                    "quality_gate": gate.get("status", "unknown"),
                    "auroc": row.get("auroc"),
                    "average_precision": row.get("average_precision"),
                }
            )
    claimable = [row for row in evidence_rows if row.get("quality_gate") == "claimable"]
    return {
        "ready": bool(claimable),
        "checked_artifacts": [str(path) for path in candidates],
        "rows": evidence_rows,
        "claimable_rows": len(claimable),
        "requirement": "At least one benchmark row with a non-empty model_path and quality_gate=claimable.",
    }


def _source_attribution_evidence(root: Path) -> dict[str, object]:
    model_path = root / "artifacts" / "source-attribution.model.json"
    eval_path = root / "artifacts" / "source-attribution-eval.json"
    robustness_path = root / "artifacts" / "source-robustness-eval.json"
    model_payload = _read_json(model_path)
    eval_payload = _read_json(eval_path)
    robustness_payload = _read_json(robustness_path)
    model_ready = bool(model_payload.get("ready")) if isinstance(model_payload, dict) else False
    ready_blockers = model_payload.get("ready_blockers", []) if isinstance(model_payload, dict) else ["source model artifact missing"]
    eval_scope_payload = eval_payload.get("evaluation_scope") if isinstance(eval_payload, dict) else {}
    eval_scope = cast(dict[str, object], eval_scope_payload) if isinstance(eval_scope_payload, dict) else {}
    eval_non_resubstitution = bool(eval_payload) and not bool(eval_scope.get("resubstitution", True))
    gate_payload = eval_payload.get("heldout_claim_gate") if isinstance(eval_payload, dict) else {}
    gate = cast(dict[str, object], gate_payload) if isinstance(gate_payload, dict) else {}
    source_gate_ready = bool(gate.get("source_attribution_allowed", False))
    robustness_checked = bool(robustness_payload.get("source_robustness")) if isinstance(robustness_payload, dict) else False
    blockers = []
    if not model_ready:
        blockers.append("source model is missing or ready=false")
    if not eval_non_resubstitution:
        blockers.append("source-eval artifact is missing or resubstitution=true")
    if not gate:
        blockers.append("source-eval heldout_claim_gate is missing")
    elif not source_gate_ready:
        blockers.append("source-eval heldout_claim_gate is not source_attribution_allowed")
    if not robustness_checked:
        blockers.append("source robustness artifact is missing or has no transform rows")
    return {
        "ready": model_ready and eval_non_resubstitution and source_gate_ready and robustness_checked,
        "model_path": str(model_path),
        "eval_path": str(eval_path),
        "robustness_path": str(robustness_path),
        "model_ready": model_ready,
        "ready_blockers": ready_blockers if isinstance(ready_blockers, list) else [],
        "eval_non_resubstitution": eval_non_resubstitution,
        "source_gate_ready": source_gate_ready,
        "heldout_claim_gate": gate,
        "robustness_checked": robustness_checked,
        "blockers": blockers,
        "requirement": "Ready source model, held-out/non-resubstitution source-eval, heldout_claim_gate pass, and transform robustness artifact.",
    }


def _benchmark_artifact_checks(root: Path) -> dict[str, object]:
    required = [
        root / "artifacts" / "benchmark-scaffold.json",
        root / "artifacts" / "support-matrix.md",
        root / "artifacts" / "benchmark.json",
        root / "artifacts" / "benchmark.md",
        root / "artifacts" / "calibration-report.json",
        root / "artifacts" / "holdout-report.json",
        root / "artifacts" / "local-pixel-detector-eval.json",
    ]
    rows = [{"path": str(path), "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0} for path in required]
    missing = [row["path"] for row in rows if not row["exists"]]
    calibration_report = root / "artifacts" / "calibration-report.json"
    holdout_report = root / "artifacts" / "holdout-report.json"
    contract_rows = _calibration_contract_rows({"calibration_report": calibration_report, "holdout_report": holdout_report})
    contract_blockers = [row["reason"] for row in contract_rows if not row["ready"]]
    return {
        "ready": not missing and not contract_blockers,
        "required": rows,
        "missing": missing,
        "calibration_contract": {
            "ready": not contract_blockers,
            "rows": contract_rows,
            "blockers": contract_blockers,
        },
        "requirement": "Benchmark scaffold, support matrix, benchmark JSON/Markdown, and calibration report must be present.",
    }


def _calibration_contract_rows(paths: Mapping[str, Path]) -> list[dict[str, object]]:
    rows = []
    for name, path in paths.items():
        payload = _read_json(path)
        status = calibration_status(payload)
        ready = str(status.get("status", "")) == "current"
        reasons = status.get("reasons", [])
        reason_items = [str(item) for item in reasons] if isinstance(reasons, list) else []
        rows.append(
            {
                "name": name,
                "path": str(path),
                "ready": ready,
                "status": status.get("status", "missing"),
                "reason": "" if ready else f"{name}:{';'.join(reason_items)}",
                "manifest_sha256": status.get("actual_manifest_sha256", ""),
            }
        )
    return rows


def _claim_strength_evidence(root: Path) -> dict[str, object]:
    policy_path = root / "artifacts" / "claim-policy.json"
    bundle_manifest = root / "artifacts" / "claim-strength" / "release" / "sha256-manifest.json"
    payload = _read_json(policy_path)
    manifest_payload = _read_json(bundle_manifest)
    claim_strength_payload = payload.get("claim_strength") if isinstance(payload, dict) else {}
    claim_strength = cast(dict[str, object], claim_strength_payload) if isinstance(claim_strength_payload, dict) else {}
    evidence_basis_payload = claim_strength.get("evidence_basis") if isinstance(claim_strength, dict) else {}
    evidence_basis = cast(dict[str, object], evidence_basis_payload) if isinstance(evidence_basis_payload, dict) else {}
    hashes_payload = evidence_basis.get("artifact_sha256") if isinstance(evidence_basis, dict) else {}
    hashes = cast(dict[str, str], hashes_payload) if isinstance(hashes_payload, dict) else {}
    level = str(claim_strength.get("level", "L0")) if isinstance(claim_strength, dict) else "L0"
    manifest_hashes = _bundle_hashes_by_name(manifest_payload)
    blockers = []
    if not payload:
        blockers.append("claim-policy artifact is missing")
    if not claim_strength:
        blockers.append("claim_strength is missing from claim-policy artifact")
    if level in {"L3", "L4"}:
        expires_at = str(claim_strength.get("expires_at", ""))
        if not _expires_in_future(expires_at):
            blockers.append("claim_strength is expired or missing expires_at")
        eval_hashes = {key: value for key, value in hashes.items() if key in {"eval", "eval:eval", "eval:holdout_report"} and value}
        if not eval_hashes:
            blockers.append("L3/L4 claim strength requires eval or holdout artifact SHA-256 evidence")
        if not bundle_manifest.exists():
            blockers.append("claim-strength release bundle manifest is missing")
        else:
            blockers.extend(_claim_bundle_mismatches(eval_hashes, manifest_hashes, bundle_manifest.parent))
    return {
        "ready": bool(payload) and bool(claim_strength) and not blockers,
        "policy_path": str(policy_path),
        "bundle_manifest": str(bundle_manifest),
        "level": level,
        "artifact_hashes": hashes,
        "bundle_hashes": manifest_hashes,
        "blockers": blockers,
        "requirement": "Claim-policy includes claim_strength; L3/L4 docs require SHA-256-backed claim artifacts.",
    }


def _profile_inventory_evidence(root: Path) -> dict[str, object]:
    profile_dirs = [
        root / "artifacts" / "model-profiles",
        root / "artifacts" / "audio-profiles",
    ]
    records = []
    blockers = []
    enabled_profiles = 0
    for profile_dir in profile_dirs:
        if not profile_dir.exists():
            continue
        for path in sorted(profile_dir.glob("*.json")):
            payload = _read_json(path)
            if not payload:
                continue
            if not bool(payload.get("enabled")):
                continue
            enabled_profiles += 1
            model_card_path = _profile_card_path(root, path, payload, "model_card_path")
            dataset_card_path = _profile_card_path(root, path, payload, "dataset_card_path")
            record = {
                "asset_type": "optional-profile",
                "name": str(payload.get("name", path.stem)),
                "url": str(payload.get("source_url", "")),
                "license": _profile_license_value(payload),
                "checksum_sha256": str(payload.get("checkpoint_sha256", "")),
                "model_card_path": str(model_card_path) if model_card_path else "",
                "dataset_card_path": str(dataset_card_path) if dataset_card_path else "",
                "version_or_date": str(payload.get("version_or_date", payload.get("validated_at", "") or "candidate")),
                "citation": str(payload.get("citation", payload.get("source_url", ""))),
                "local_path": str(payload.get("checkpoint", path)),
                "redistribution": _profile_redistribution_status(payload),
                "install_mode": str(payload.get("install_mode", "user-provided")),
                "commercial_use": _profile_commercial_use_status(payload),
            }
            records.append(record)
    validation = validate_asset_inventory(records)
    validation_blockers = cast(list[object], validation.get("blockers")) if isinstance(validation, dict) and isinstance(validation.get("blockers"), list) else []
    blockers.extend(str(blocker) for blocker in validation_blockers)
    for index, record in enumerate(records, start=1):
        if not record["url"]:
            blockers.append(f"enabled profile {index} missing required field: url")
        if not record["license"]:
            blockers.append(f"enabled profile {index} missing required field: license")
        if not record["checksum_sha256"]:
            blockers.append(f"enabled profile {index} missing required field: checksum_sha256")
        blockers.extend(_profile_card_blockers(index, "model_card_path", record["model_card_path"], "deepfake-lens-model-data-card-v1"))
        blockers.extend(_profile_card_blockers(index, "dataset_card_path", record["dataset_card_path"], "deepfake-lens-dataset-card-v1"))
    return {
        "ready": enabled_profiles == 0 or not blockers,
        "enabled_profiles": enabled_profiles,
        "records": records,
        "validation": validation,
        "blockers": blockers,
        "requirement": "Enabled profiles must expose source URL, license, checksum, model card, dataset card, redistribution, install mode, and commercial-use fields.",
    }


def _docs_evidence(root: Path) -> dict[str, object]:
    rows = []
    for relative in REQUIRED_GUIDE_FILES:
        path = root / relative
        rows.append({"path": relative, "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0})
    missing = [str(row["path"]) for row in rows if not row["exists"]]
    return {
        "ready": not missing,
        "required": rows,
        "missing": missing,
        "requirement": "Operator, model/data install, benchmark reproduction, claim, privacy, and support matrix docs are required.",
    }


def _security_privacy_evidence(root: Path) -> dict[str, object]:
    security_path = root / "artifacts" / "security-check.json"
    payload = _read_json(security_path)
    checks_payload = payload.get("checks") if isinstance(payload, dict) else []
    checks = cast(list[object], checks_payload) if isinstance(checks_payload, list) else []
    findings_payload = payload.get("findings") if isinstance(payload, dict) else []
    findings = cast(list[object], findings_payload) if isinstance(findings_payload, list) else []
    blockers = []
    if not payload:
        blockers.append("security-check artifact is missing")
    elif not bool(payload.get("passed")):
        blockers.append("security-check did not pass")
    if payload and not _has_passed_check(checks, "web binds localhost by default"):
        blockers.append("local-only web binding check missing")
    if findings:
        blockers.append("security-check has findings")
    return {
        "ready": not blockers,
        "security_path": str(security_path),
        "passed": bool(payload.get("passed")) if isinstance(payload, dict) else False,
        "checks": checks,
        "findings": findings,
        "blockers": blockers,
        "requirement": "Release requires a passing local-only security check with web binding and privacy guardrails.",
    }


def _local_first_dependency_evidence(root: Path) -> dict[str, object]:
    from .security import build_local_first_dependency_check

    payload = build_local_first_dependency_check(root)
    return {
        "ready": bool(payload.get("passed")),
        "version": payload.get("version", ""),
        "checks": payload.get("checks", []),
        "network_findings": payload.get("network_findings", []),
        "requirement": "Runtime dependencies stay empty and scan/eval/train avoid unexpected outbound network markers.",
    }


def _read_json(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _release_blockers(
    *,
    missing_files: list[object],
    entrypoint_present: bool,
    package_metadata_current: bool,
    benchmark_artifacts: dict[str, object],
    claim_strength_evidence: dict[str, object],
    profile_inventory_evidence: dict[str, object],
    docs_evidence: dict[str, object],
    security_privacy_evidence: dict[str, object],
    local_first: dict[str, object],
) -> list[str]:
    blockers = [f"missing required file: {path}" for path in missing_files]
    if not entrypoint_present:
        blockers.append("console entrypoint is missing from pyproject.toml")
    if not package_metadata_current:
        blockers.append("package metadata is missing or stale")
    blockers.extend(f"benchmark artifact gate: {item}" for item in _strings(benchmark_artifacts.get("missing")))
    calibration_payload = benchmark_artifacts.get("calibration_contract")
    calibration_contract = cast(dict[str, object], calibration_payload) if isinstance(calibration_payload, dict) else {}
    blockers.extend(f"calibration contract gate: {item}" for item in _strings(calibration_contract.get("blockers")))
    blockers.extend(f"claim gate: {item}" for item in _strings(claim_strength_evidence.get("blockers")))
    blockers.extend(f"profile inventory gate: {item}" for item in _strings(profile_inventory_evidence.get("blockers")))
    blockers.extend(f"docs gate: {item}" for item in _strings(docs_evidence.get("missing")))
    blockers.extend(f"security/privacy gate: {item}" for item in _strings(security_privacy_evidence.get("blockers")))
    if not bool(local_first.get("ready")):
        blockers.append("local-first dependency gate did not pass")
    return blockers


def _full_release_limitations(benchmark_evidence: dict[str, object], source_evidence: dict[str, object]) -> list[str]:
    limitations = []
    if not bool(benchmark_evidence.get("ready")):
        limitations.append("full model release requires at least one claimable model benchmark row")
    if not bool(source_evidence.get("ready")):
        limitations.extend(f"source attribution gate: {item}" for item in _strings(source_evidence.get("blockers")))
    return limitations


def _strings(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def _profile_card_path(root: Path, profile_path: Path, payload: dict[str, object], key: str) -> Path | None:
    raw_value = str(payload.get(key, "") or "")
    if not raw_value:
        return None
    candidate = Path(raw_value)
    if candidate.is_absolute():
        return candidate
    profile_relative = profile_path.parent / candidate
    if profile_relative.exists():
        return profile_relative
    return root / candidate


def _profile_card_blockers(index: int, key: str, path_value: object, expected_version: str) -> list[str]:
    raw_path = str(path_value or "")
    if not raw_path:
        return [f"enabled profile {index} missing required field: {key}"]
    path = Path(raw_path)
    if not path.exists() or not path.is_file():
        return [f"enabled profile {index} {key} artifact missing: {raw_path}"]
    payload = _read_json(path)
    if str(payload.get("version", "")) != expected_version:
        return [f"enabled profile {index} {key} has unexpected version"]
    return []


def _has_passed_check(checks: list[object], name: str) -> bool:
    for check in checks:
        if not isinstance(check, dict):
            continue
        if str(check.get("name", "")) == name and bool(check.get("passed")):
            return True
    return False


def _bundle_hashes_by_name(payload: dict[str, object]) -> dict[str, str]:
    rows_payload = payload.get("artifacts") if isinstance(payload, dict) else []
    rows = cast(list[object], rows_payload) if isinstance(rows_payload, list) else []
    output = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name", ""))
        sha256 = str(row.get("sha256", ""))
        if name and sha256:
            output[name] = sha256
    return output


def _profile_license_value(payload: dict[str, object]) -> str:
    license_value = payload.get("license", "")
    if isinstance(license_value, dict):
        return str(license_value.get("status", "") or license_value.get("name", "") or license_value.get("source_url", ""))
    return str(license_value)


def _profile_redistribution_status(payload: dict[str, object]) -> str:
    value = str(payload.get("redistribution", "") or "")
    if value:
        return value
    return "unknown"


def _profile_commercial_use_status(payload: dict[str, object]) -> str:
    value = str(payload.get("commercial_use", "") or "")
    if value:
        return value
    return "needs_review"


def _claim_bundle_mismatches(expected_hashes: Mapping[str, object], manifest_hashes: Mapping[str, str], bundle_dir: Path) -> list[str]:
    expected_names = {
        "eval": ("eval.json", "holdout-eval.json"),
        "eval:eval": ("eval.json", "holdout-eval.json"),
        "eval:holdout_report": ("holdout-report.json",),
    }
    blockers = []
    for key, expected in expected_hashes.items():
        names = expected_names.get(str(key), ())
        if not names:
            continue
        matched = False
        for name in names:
            if manifest_hashes.get(name) != expected:
                continue
            path = bundle_dir / name
            if not path.exists() or not path.is_file():
                blockers.append(f"claim-strength bundle artifact missing for {key}: {name}")
                continue
            try:
                actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                blockers.append(f"claim-strength bundle artifact unreadable for {key}: {name}")
                continue
            if actual_hash != expected:
                blockers.append(f"claim-strength bundle file hash mismatch for {key}: {name}")
                continue
            matched = True
            break
        key_specific_blocker = any(f" for {key}" in blocker for blocker in blockers)
        if not matched and not key_specific_blocker:
            blockers.append(f"claim-strength bundle hash mismatch for {key}")
    return blockers


def _expires_in_future(value: str) -> bool:
    try:
        return date.fromisoformat(value) >= date.today()
    except ValueError:
        return False
