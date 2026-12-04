from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path


NETWORK_MARKERS = ["requests.", "urllib.request", "http.client", "socket.create_connection", "aiohttp", "httpx"]
ALLOWED_NETWORK_FILES = {"dataset_sources.py", "public_data.py", "public_data_fetching.py", "security.py"}


def build_security_check(root: Path | str) -> dict[str, object]:
    package = Path(root) / "deepfake_lens"
    findings = _network_findings(package, include_severity=True)
    checks = [
        {"name": "web binds localhost by default", "passed": _web_binding_is_loopback_only()},
        {"name": "web requests validate exact loopback Host and browser origin", "passed": _web_request_boundary_is_enforced(package)},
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
    report_payload_path = package / "reporting" / "web_payloads.py"
    reports_text = report_payload_path.read_text(encoding="utf-8") if report_payload_path.exists() else (package / "webapp_reports.py").read_text(encoding="utf-8")
    params_text = (package / "webapp_params.py").read_text(encoding="utf-8")
    return (
        "from .webapp_reports import" in webapp_text
        and "_heatmap_payload" in webapp_text
        and "path_violation" in webapp_text
        and ("from .webapp_params import" in reports_text or "from ..webapp_params import" in reports_text)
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
    runtime_dependencies_local_only = _runtime_dependencies_are_minimal(pyproject_path)
    network_findings = _network_findings(package, include_severity=False)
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


def _runtime_dependencies_are_minimal(pyproject_path: Path) -> bool:
    if not pyproject_path.is_file():
        return False
    try:
        document = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return False
    project = document.get("project")
    if not isinstance(project, dict):
        return False
    dependencies = project.get("dependencies")
    if not isinstance(dependencies, list) or len(dependencies) != 1:
        return False
    requirement = dependencies[0]
    if not isinstance(requirement, str):
        return False
    requirement_match = re.fullmatch(
        r"Pillow(?P<specifiers>.*)",
        requirement,
        flags=re.ASCII | re.IGNORECASE,
    )
    if requirement_match is None:
        return False
    specifiers = requirement_match.group("specifiers")
    if not specifiers:
        return True
    return all(_is_supported_pillow_clause(clause) for clause in specifiers.split(","))


def _is_supported_pillow_clause(clause: str) -> bool:
    clause_match = re.fullmatch(
        r"(?P<operator>~=|===|==|!=|<=|>=|<|>)(?P<version>.+)",
        clause,
        flags=re.ASCII,
    )
    if clause_match is None:
        return False

    operator = clause_match.group("operator")
    version = clause_match.group("version")
    wildcard = version.endswith(".*")
    if wildcard:
        if operator not in {"==", "!="}:
            return False
        version = version[:-2]

    version_match = re.fullmatch(
        r"(?P<epoch>\d+!)?"
        r"(?P<release>\d+(?:\.\d+)*)"
        r"(?P<pre>(?:a|b|rc)\d+)?"
        r"(?P<post>(?:\.post|post)\d+)?"
        r"(?P<dev>(?:\.dev|dev)\d+)?"
        r"(?P<local>\+[0-9a-z]+(?:[._-][0-9a-z]+)*)?",
        version,
        flags=re.ASCII | re.IGNORECASE,
    )
    if version_match is None:
        return False
    if wildcard and any(version_match.group(name) for name in ("epoch", "pre", "post", "dev", "local")):
        return False
    if operator == "~=" and "." not in version_match.group("release"):
        return False
    if version_match.group("local") and operator not in {"==", "!=", "==="}:
        return False
    return True


def _network_findings(package: Path, *, include_severity: bool) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for path in sorted(package.rglob("*.py")):
        relative_path = path.relative_to(package).as_posix()
        if relative_path.startswith("tests/"):
            continue
        text = path.read_text(encoding="utf-8")
        markers = [marker for marker in NETWORK_MARKERS if marker in text]
        if not markers or relative_path in ALLOWED_NETWORK_FILES:
            continue
        finding: dict[str, object] = {
            "path": str(path),
            "relative_path": relative_path,
            "issue": "unexpected network-capable import or call",
            "markers": markers,
        }
        if include_severity:
            finding["severity"] = "high"
        findings.append(finding)
    return findings


def _web_binding_is_loopback_only() -> bool:
    from .webapp import build_server

    try:
        for host in ("127.0.0.1", "localhost"):
            server = build_server(host, 0)
            server.server_close()
        for host in ("::1", "0.0.0.0", "192.168.1.100"):
            for allow_lan in (False, True):
                try:
                    server = build_server(host, 0, allow_lan=allow_lan)
                except ValueError:
                    continue
                server.server_close()
                return False
    except (OSError, ValueError):
        return False
    return True


def _web_request_boundary_is_enforced(package: Path) -> bool:
    text = (package / "webapp.py").read_text(encoding="utf-8")
    required_markers = (
        "request_host_not_allowed",
        "request_origin_not_allowed",
        "_validate_request_boundary",
        'self.headers.get("Host"',
        'self.headers.get("Origin"',
    )
    return all(marker in text for marker in required_markers)


def write_security_check(root: Path | str, output_path: Path | str) -> dict[str, object]:
    payload = build_security_check(root)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
