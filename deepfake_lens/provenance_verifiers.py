from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .provenance_verifier_payloads import classify_verifier_result, hash_json, hash_text, parse_verifier_payload, verifier_payload_parse_error
from .provenance_verifier_results import missing_verifier_result, redacted_command, verifier_result, verifier_runtime_error_result, watermark_config_error_result


def run_c2pa_verifier(path: Path | str, *, tool: str | None = None, timeout_seconds: float = 30.0) -> dict[str, object]:
    executable = _resolve_executable(tool or "c2patool")
    if not executable:
        return missing_verifier_result("c2patool", "c2pa_trust", tool or "c2patool")
    command = [executable, str(Path(path)), "trust"]
    version_info = _verifier_version(executable, timeout_seconds=timeout_seconds)
    return _run_official_verifier(command, verifier="c2patool", kind="c2pa_trust", timeout_seconds=timeout_seconds, version_info=version_info)


def run_watermark_verifier(path: Path | str, *, command_template: str | None, timeout_seconds: float = 30.0) -> dict[str, object]:
    if not command_template:
        return watermark_config_error_result(
            status="unsupported",
            availability_status="not_configured",
            requested="watermark",
            limitation_code="verifier_not_configured",
            reason="no local watermark verifier command was configured",
        )
    try:
        rendered = command_template.format(path=str(Path(path)))
        command = shlex.split(rendered)
    except (KeyError, IndexError, ValueError) as exc:
        return watermark_config_error_result(
            status="error",
            availability_status="template_invalid",
            requested=command_template,
            limitation_code="invalid_verifier_template",
            reason=f"invalid watermark verifier command template: {exc}",
        )
    if "{path}" not in command_template:
        command.append(str(Path(path)))
    if not command:
        return watermark_config_error_result(
            status="unsupported",
            availability_status="not_configured",
            requested="",
            limitation_code="verifier_not_configured",
            reason="watermark verifier command is empty",
        )
    executable = _resolve_executable(command[0])
    if not executable:
        return missing_verifier_result("watermark", "provider_watermark", command[0])
    command[0] = executable
    version_info = _verifier_version(executable, timeout_seconds=timeout_seconds)
    return _run_official_verifier(command, verifier="watermark", kind="provider_watermark", timeout_seconds=timeout_seconds, version_info=version_info)


def _resolve_executable(value: str) -> str | None:
    if _looks_like_path(value):
        candidate = Path(value).expanduser()
        if candidate.exists() and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return None
    return shutil.which(value)


def _looks_like_path(value: str) -> bool:
    return "/" in value or "\\" in value or value.startswith(".")


def _run_official_verifier(
    command: list[str],
    *,
    verifier: str,
    kind: str,
    timeout_seconds: float,
    version_info: dict[str, object],
) -> dict[str, object]:
    command_sha256 = hash_json(command)
    try:
        completed = subprocess.run(
            command,
            text=True,
            capture_output=True,
            timeout=max(0.1, float(timeout_seconds)),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _timeout_text(exc.stdout)
        stderr = _timeout_text(exc.stderr)
        return verifier_result(
            "timeout",
            verifier=verifier,
            kind=kind,
            command=command,
            command_sha256=command_sha256,
            stdout=stdout,
            stderr=stderr,
            version_info=version_info,
            reason=f"verifier timed out after {timeout_seconds} seconds",
            timeout_seconds=timeout_seconds,
            timeout_status="timed_out",
            limitation_code="verifier_timeout",
        )
    except OSError as exc:
        return verifier_runtime_error_result(
            verifier=verifier,
            kind=kind,
            command=command,
            command_sha256=command_sha256,
            timeout_seconds=timeout_seconds,
            version_info=version_info,
            reason=str(exc),
        )

    payload = parse_verifier_payload(completed.stdout)
    status = (
        "parse_error"
        if verifier_payload_parse_error(payload, completed.stdout)
        else classify_verifier_result(payload, completed.stdout, completed.stderr, completed.returncode, kind=kind)
    )
    return verifier_result(
        status,
        verifier=verifier,
        kind=kind,
        command=command,
        command_sha256=command_sha256,
        stdout=completed.stdout,
        stderr=completed.stderr,
        version_info=version_info,
        returncode=completed.returncode,
        payload=payload,
        timeout_seconds=timeout_seconds,
        timeout_status="completed",
        limitation_code="verifier_parse_error" if status == "parse_error" else "",
    )


def _verifier_version(executable: str, *, timeout_seconds: float) -> dict[str, object]:
    command = [executable, "--version"]
    command_sha256 = hash_json(command)
    try:
        completed = subprocess.run(
            command,
            text=True,
            capture_output=True,
            timeout=max(0.1, min(5.0, float(timeout_seconds))),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _timeout_text(exc.stdout)
        stderr = _timeout_text(exc.stderr)
        return _version_result("timeout", command, command_sha256, stdout, stderr, reason="version command timed out")
    except OSError as exc:
        return _version_result("error", command, command_sha256, "", "", reason=str(exc))
    status = "ok" if completed.returncode == 0 else "error"
    return _version_result(status, command, command_sha256, completed.stdout, completed.stderr, returncode=completed.returncode)


def _version_result(status: str, command: list[str], command_sha256: str, stdout: str, stderr: str, *, returncode: int | None = None, reason: str = "") -> dict[str, object]:
    result: dict[str, object] = {
        "status": status,
        "attempted": True,
        "command": redacted_command(command),
        "command_sha256": command_sha256,
        "raw_output_sha256": hash_text(f"{stdout}\n---stderr---\n{stderr}"),
        "stdout_preview": stdout[:500],
        "stderr_preview": stderr[:500],
    }
    if returncode is not None:
        result["returncode"] = returncode
    if reason:
        result["reason"] = reason
    return result
def _timeout_text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
