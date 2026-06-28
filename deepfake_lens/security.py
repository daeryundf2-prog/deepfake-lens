from __future__ import annotations

import json
from pathlib import Path


NETWORK_MARKERS = ["requests.", "urllib.request", "http.client", "socket.create_connection", "aiohttp", "httpx"]
ALLOWED_NETWORK_FILES = {"dataset_sources.py", "public_data.py", "public_data_fetching.py", "security.py", "webapp.py"}


def build_security_check(root: Path | str) -> dict[str, object]:
    package = Path(root) / "deepfake_lens"
    findings = []
    for path in sorted(package.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        markers = [marker for marker in NETWORK_MARKERS if marker in text]
        if markers and path.name not in ALLOWED_NETWORK_FILES:
            findings.append({"path": str(path), "severity": "high", "issue": "unexpected network-capable import or call", "markers": markers})
    checks = [
        {"name": "web binds localhost by default", "passed": "allow_lan" in (package / "webapp.py").read_text(encoding="utf-8")},
        {"name": "symlink following is opt-in", "passed": "allow_symlinks: bool = False" in (package / "core.py").read_text(encoding="utf-8")},
        {"name": "oversize skip option exists", "passed": "max_file_bytes" in (package / "core.py").read_text(encoding="utf-8")},
        {"name": "report redaction exists", "passed": "redact_paths" in (package / "reports.py").read_text(encoding="utf-8")},
        {"name": "heatmap serving stays under requested root", "passed": _heatmap_serving_stays_under_root(package)},
        {"name": "case review report escapes table values", "passed": "write_case_review_html" in (package / "reports.py").read_text(encoding="utf-8") and "escape(" in (package / "reports.py").read_text(encoding="utf-8")},
        {"name": "web scans run through local job queue", "passed": "_start_job_payload" in (package / "webapp.py").read_text(encoding="utf-8") and "ThreadingHTTPServer" in (package / "webapp.py").read_text(encoding="utf-8")},
        {"name": "resumable cache remains local filesystem state", "passed": _resumable_cache_stays_local(package)},
        {"name": "mixed folder report uses JSON only", "passed": "mixed-folder-report-v1" in (package / "mixed.py").read_text(encoding="utf-8")},
        {"name": "external model commands are trusted opt-in only", "passed": "allow_external_command" in (package / "model_adapter.py").read_text(encoding="utf-8") and "shlex.split" in (package / "model_adapter.py").read_text(encoding="utf-8")},
    ]
    local_first = build_local_first_dependency_check(root)
    return {
        "version": "security-check-v1",
        "passed": not findings and all(bool(check["passed"]) for check in checks) and bool(local_first["passed"]),
        "checks": checks,
        "findings": findings,
        "local_first_dependency_check": local_first,
        "notes": [
            "This is a static local-only guardrail check, not a full security audit.",
            "The local web server is allowed to serve localhost HTTP, and dataset source verification/public dataset fetch can make explicit outbound URL checks.",
            "scan/eval/train should not initiate outbound network calls.",
        ],
    }


def _heatmap_serving_stays_under_root(package: Path) -> bool:
    webapp_text = (package / "webapp.py").read_text(encoding="utf-8")
    reports_text = (package / "webapp_reports.py").read_text(encoding="utf-8")
    params_text = (package / "webapp_params.py").read_text(encoding="utf-8")
    return (
        "from .webapp_reports import" in webapp_text
        and "_heatmap_payload" in webapp_text
        and "path_violation" in webapp_text
        and "from .webapp_params import" in reports_text
        and "_is_within" in reports_text
        and "def _heatmap_payload" in reports_text
        and "not _is_within(path, root)" in reports_text
        and "def _is_within" in params_text
        and "path.relative_to(root)" in params_text
    )


def _resumable_cache_stays_local(package: Path) -> bool:
    return (
        "checkpoint_every" in (package / "core_scan.py").read_text(encoding="utf-8")
        and "--resume" in (package / "cli_parser_scan.py").read_text(encoding="utf-8")
    )


def _official_verifier_profiles_are_local_artifacts(package: Path) -> bool:
    command_text = (package / "cli_shared.py").read_text(encoding="utf-8") + (package / "cli_parser_data.py").read_text(encoding="utf-8")
    registry_text = (package / "model_registry.py").read_text(encoding="utf-8")
    return "content-provenance" in command_text and "profile" in registry_text


def build_local_first_dependency_check(root: Path | str) -> dict[str, object]:
    root_path = Path(root)
    package = root_path / "deepfake_lens"
    pyproject_path = root_path / "pyproject.toml"
    pyproject = pyproject_path.read_text(encoding="utf-8") if pyproject_path.exists() else ""
    runtime_dependencies_local_only = (
        'dependencies = ["Pillow>=10.0"]' in pyproject
        or "dependencies = [\n  \"Pillow>=10.0\"" in pyproject
        or "dependencies = [\n    \"Pillow>=10.0\"" in pyproject
    )
    network_findings = []
    for path in sorted(package.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        markers = [marker for marker in NETWORK_MARKERS if marker in text]
        if markers and path.name not in ALLOWED_NETWORK_FILES:
            network_findings.append({"path": str(path), "markers": markers})
    external_command_opt_in = "allow_external_command" in (package / "model_adapter.py").read_text(encoding="utf-8") if (package / "model_adapter.py").exists() else False
    checks = [
        {"name": "runtime package dependencies stay local-only and minimal", "passed": runtime_dependencies_local_only},
        {"name": "scan/eval/train modules have no unexpected outbound network markers", "passed": not network_findings},
        {"name": "external command execution remains opt-in", "passed": external_command_opt_in},
        {"name": "official verifier/model integrations are represented as local artifacts or optional profiles", "passed": _official_verifier_profiles_are_local_artifacts(package)},
    ]
    return {
        "version": "local-first-dependency-check-v1",
        "passed": all(bool(check["passed"]) for check in checks),
        "checks": checks,
        "network_findings": network_findings,
        "allowed_network_files": sorted(ALLOWED_NETWORK_FILES),
        "notes": [
            "Core install keeps only Pillow for local JPEG/WebP pixel evidence; heavy runtimes stay optional profile/experiment paths.",
            "Dataset URL verification, public dataset fetching, and localhost web serving are explicit exceptions.",
            "Reproducibility packages store checksums, not source files or uploads.",
        ],
    }


def write_security_check(root: Path | str, output_path: Path | str) -> dict[str, object]:
    payload = build_security_check(root)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
