from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from scripts.headed_agbrowse_qa_artifacts import write_json
from scripts.headed_agbrowse_qa_evidence import JSON_ARTIFACTS
from scripts.headed_agbrowse_qa_evidence import TEXT_ARTIFACTS
from scripts.headed_agbrowse_qa_runtime import listener_pids
from scripts.headed_agbrowse_qa_runtime import port_listens
from scripts.headed_agbrowse_qa_runtime import terminate_owned


class SessionConfig(Protocol):
    @property
    def app_port(self) -> int: ...

    @property
    def cdp_port(self) -> int: ...

    @property
    def evidence_dir(self) -> Path: ...

    @property
    def fixture_folder(self) -> Path: ...


class SessionRunner(Protocol):
    def run(self, command: list[str], artifact: Path | None = None) -> str: ...


def reset_run_artifacts(
    evidence_dir: Path, viewports: tuple[tuple[int, int], ...]
) -> None:
    for filename in (
        "commands.log",
        "interaction.log",
        "server.log",
        "agbrowse-start-headed.log",
        "agbrowse-stop.log",
    ):
        _ = (evidence_dir / filename).write_text("", encoding="utf-8")
    for width, height in viewports:
        viewport_dir = evidence_dir / f"{width}x{height}"
        viewport_dir.mkdir(parents=True, exist_ok=True)
        for filename in (*TEXT_ARTIFACTS, *JSON_ARTIFACTS):
            _ = (viewport_dir / filename).write_bytes(b"")
        _ = (viewport_dir / "screenshot.png").write_bytes(b"")


def ownership_payload(
    config: SessionConfig,
    browser_home: Path,
    server_pid: int | None,
    browser_pids: tuple[int, ...],
) -> dict[str, object]:
    return {
        "appPort": config.app_port,
        "cdpPort": config.cdp_port,
        "fixtureFolder": str(config.fixture_folder),
        "browserHome": str(browser_home),
        "serverPid": server_pid if server_pid is not None else "pending",
        "browserPids": list(browser_pids) if browser_pids else ["pending"],
        "preExistingSessionOnSelectedCdpPort": False,
        "agbrowseStopScope": "isolated BROWSER_AGENT_HOME and explicit CDP_PORT",
    }


def write_interaction(config: SessionConfig, line: str) -> None:
    with (config.evidence_dir / "interaction.log").open("a", encoding="utf-8") as output:
        _ = output.write(line + "\n")


def cleanup_session(
    config: SessionConfig,
    runner: SessionRunner,
    server: subprocess.Popen[bytes] | None,
    browser_home: Path,
) -> dict[str, object]:
    failures: list[str] = []
    app_listeners_before = _safe_listener_pids(config.app_port, failures)
    cdp_listeners_before = _safe_listener_pids(config.cdp_port, failures)
    server_pid = server.pid if server is not None else None
    browser_home_owned = (
        browser_home.exists()
        and browser_home.name.startswith("deepfake-lens-t9-agbrowse-")
    )
    app_processes_owned = not app_listeners_before or (
        server_pid is not None and set(app_listeners_before) <= {server_pid}
    )
    cdp_processes_owned = _cdp_processes_owned(
        cdp_listeners_before, browser_home, config.cdp_port, failures
    )
    owned_only = browser_home_owned and app_processes_owned and cdp_processes_owned
    stop_result = "not-started"
    stop_passed = False
    if not browser_home_owned:
        failures.append("browser-home-not-owned")
    if not app_processes_owned:
        failures.append("app-listener-not-owned")
    if not cdp_processes_owned:
        failures.append("cdp-listener-not-owned")
    if owned_only and not failures:
        try:
            stop_result = runner.run(
                ["agbrowse", "stop"],
                config.evidence_dir / "agbrowse-stop.log",
            )
            stop_passed = True
        except RuntimeError as exc:
            stop_result = f"failed:{exc}"
            failures.append("agbrowse-stop-failed")
    else:
        stop_result = "skipped:ownership-not-proven"
    server_result = terminate_owned(server)
    if browser_home_owned and stop_passed:
        shutil.rmtree(browser_home, ignore_errors=True)
    app_listeners = _safe_listener_pids(config.app_port, failures)
    cdp_listeners = _safe_listener_pids(config.cdp_port, failures)
    if app_listeners or port_listens(config.app_port):
        failures.append("app-listeners-remain")
    if cdp_listeners or port_listens(config.cdp_port):
        failures.append("cdp-listeners-remain")
    if browser_home.exists():
        failures.append("browser-home-remains")
    passed = (
        stop_passed
        and owned_only
        and not failures
    )
    payload: dict[str, object] = {
        "passed": passed,
        "appPort": config.app_port,
        "cdpPort": config.cdp_port,
        "appListenersAfter": list(app_listeners),
        "cdpListenersAfter": list(cdp_listeners),
        "browserHomeExistsAfter": browser_home.exists(),
        "serverResult": server_result,
        "agbrowseStopResult": stop_result,
        "ownedOnly": owned_only,
        "failureReasons": list(dict.fromkeys(failures)),
        "ownershipChecks": {
            "browserHome": browser_home_owned,
            "appProcesses": app_processes_owned,
            "cdpProcesses": cdp_processes_owned,
            "appListenersBefore": list(app_listeners_before),
            "cdpListenersBefore": list(cdp_listeners_before),
        },
    }
    receipt = (
        "# T9 cleanup receipt\n\n"
        f"- passed: `{str(passed).lower()}`\n"
        f"- app port `{config.app_port}` listeners after cleanup: `{list(app_listeners)}`\n"
        f"- CDP port `{config.cdp_port}` listeners after cleanup: `{list(cdp_listeners)}`\n"
        f"- browser home exists after cleanup: `{str(browser_home.exists()).lower()}`\n"
        f"- server: `{server_result}`\n"
        f"- agbrowse stop: `{stop_result}`\n"
        f"- failure reasons: `{list(dict.fromkeys(failures))}`\n"
        "- scope: only the recorded server process and isolated agbrowse home/CDP port were stopped.\n"
    )
    _ = (config.evidence_dir / "cleanup-receipt.md").write_text(receipt, encoding="utf-8")
    write_json(config.evidence_dir / "cleanup-receipt.json", payload)
    return payload


def write_done_claim(
    config: SessionConfig,
    passed: bool,
    failure: str,
    verdicts: dict[str, object],
    cleanup: dict[str, object],
    evidence: dict[str, object],
) -> None:
    scans = {
        viewport: _mapping(row).get("scan", {})
        for viewport, row in verdicts.items()
    }
    write_json(config.evidence_dir / "sample-scan-results.json", scans)
    payload: dict[str, object] = {
        "version": "deepfake-lens-headed-agbrowse-done-claim-v1",
        "passed": passed,
        "scope": "local alpha/dev pilot candidate signals requiring expert review",
        "failure": failure,
        "viewports": verdicts,
        "languageToggle": _mapping(evidence.get("languageToggle")),
        "evidenceValidation": evidence,
        "sampleScan": scans,
        "cleanup": cleanup,
        "claimCaps": {
            "production": False,
            "courtReady": False,
            "finalVerdict": False,
        },
    }
    write_json(config.evidence_dir / "DoneClaim.json", payload)
    lines = [
        "# T9 Done Claim",
        "",
        f"- passed: `{str(passed).lower()}`",
        "- scope: local alpha/dev pilot; candidate signals require expert review.",
        "- production/court/final-verdict claims: not made.",
        f"- failure: `{failure or 'none'}`",
        "- invocation: `python scripts/headed_agbrowse_qa.py --app-url http://127.0.0.1 --app-port <port> --cdp-port <port> --evidence-dir <path> --language ko --fixture-folder fixtures/deepfake-lens-sample`",
        "- binary observables: exact viewport, no overflow, CTA visible/in viewport, required flow visible, distinct states, zero unclassified console errors, candidate row count >= 1, and no selected-port listeners after cleanup.",
        "",
        "## Viewports",
    ]
    for viewport, row in verdicts.items():
        verdict = _mapping(row)
        lines.append(
            f"- `{viewport}`: passed=`{verdict.get('passed')}` failures=`{json.dumps(verdict.get('failures', []))}` artifacts=`{viewport}/`"
        )
    _ = (config.evidence_dir / "DoneClaim.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def process_owns_browser_session(pid: int, browser_home: Path, cdp_port: int) -> bool:
    try:
        completed = subprocess.run(
            ["ps", "eww", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"process ownership probe timeout: pid {pid}") from None
    command = completed.stdout
    return (
        completed.returncode == 0
        and str(browser_home.resolve()) in command
        and str(cdp_port) in command
    )


def _safe_listener_pids(port: int, failures: list[str]) -> tuple[int, ...]:
    try:
        return listener_pids(port)
    except RuntimeError as exc:
        failures.append(str(exc))
        return ()


def _cdp_processes_owned(
    pids: tuple[int, ...], browser_home: Path, cdp_port: int, failures: list[str]
) -> bool:
    try:
        return all(
            process_owns_browser_session(pid, browser_home, cdp_port) for pid in pids
        )
    except RuntimeError as exc:
        failures.append(str(exc))
        return False
