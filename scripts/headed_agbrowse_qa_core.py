from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Final

from scripts.headed_agbrowse_qa_artifacts import write_json
from scripts.headed_agbrowse_qa_capture import capture_viewport
from scripts.headed_agbrowse_qa_evidence import validate_evidence_dir
from scripts.headed_agbrowse_qa_evidence_bundle import declare_done_claim_evidence
from scripts.headed_agbrowse_qa_evidence_bundle import reset_current_run_evidence
from scripts.headed_agbrowse_qa_evidence_bundle import validate_current_run_bundle
from scripts.headed_agbrowse_qa_evidence_bundle import write_current_run_manifest
from scripts.headed_agbrowse_qa_input_binding import capture_input_binding
from scripts.headed_agbrowse_qa_input_binding import verify_capture_input_binding
from scripts.headed_agbrowse_qa_runtime import assert_ports_free
from scripts.headed_agbrowse_qa_runtime import listener_pids
from scripts.headed_agbrowse_qa_runtime import start_server
from scripts.headed_agbrowse_qa_runtime import wait_for_server
from scripts.headed_agbrowse_qa_session import cleanup_session
from scripts.headed_agbrowse_qa_session import ownership_payload
from scripts.headed_agbrowse_qa_session import write_done_claim
from scripts.headed_agbrowse_qa_types import CommandRunner
from scripts.headed_agbrowse_qa_types import QaConfig


VIEWPORTS: Final = ((375, 812), (768, 900), (1280, 900))


def run_qa(config: QaConfig) -> bool:
    reset_current_run_evidence(config.evidence_dir, VIEWPORTS)
    capture_inputs = capture_input_binding(config)
    browser_home = Path(tempfile.mkdtemp(prefix="deepfake-lens-t9-agbrowse-"))
    runner = CommandRunner(config, browser_home)
    server: subprocess.Popen[bytes] | None = None
    verdicts: dict[str, object] = {}
    failure = ""
    write_json(
        config.evidence_dir / "owned-resources.json",
        ownership_payload(config, browser_home, None, ()),
    )
    try:
        assert_ports_free(config)
        server = start_server(config, config.evidence_dir / "server.log")
        wait_for_server(config.page_url, server)
        _ = runner.run(
            ["agbrowse", "start", "--headed", "--port", str(config.cdp_port)],
            config.evidence_dir / "agbrowse-start-headed.log",
        )
        write_json(
            config.evidence_dir / "owned-resources.json",
            ownership_payload(
                config, browser_home, server.pid, listener_pids(config.cdp_port)
            ),
        )
        for width, height in VIEWPORTS:
            verdicts[f"{width}x{height}"] = capture_viewport(
                config, runner, width, height
            )
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        failure = str(exc)
    finally:
        cleanup = cleanup_session(config, runner, server, browser_home)
    input_verification = verify_capture_input_binding(config, capture_inputs)
    if input_verification["passed"] is not True and not failure:
        failure = "capture input binding validation failed"
    evidence = validate_evidence_dir(config.evidence_dir, VIEWPORTS)
    passed = (
        not failure
        and len(verdicts) == len(VIEWPORTS)
        and all(bool(_mapping(row).get("passed")) for row in verdicts.values())
        and cleanup["passed"] is True
        and input_verification["passed"] is True
        and evidence["passed"] is True
    )
    if not failure and evidence["passed"] is not True:
        failure = "evidence validation failed"
    write_done_claim(config, passed, failure, verdicts, cleanup, evidence)
    declare_done_claim_evidence(config.evidence_dir, VIEWPORTS)
    capture_input_evidence = {
        "beforeLaunch": capture_inputs,
        "afterCleanup": input_verification["afterCleanup"],
        "verifiedUnchangedAfterCleanup": input_verification["passed"],
        "verificationFailures": input_verification["failures"],
    }
    write_current_run_manifest(
        config.evidence_dir,
        config.repo_root,
        VIEWPORTS,
        capture_inputs=capture_input_evidence,
    )
    bundle = validate_current_run_bundle(
        config.evidence_dir, VIEWPORTS, repo_root=config.repo_root
    )
    if bundle["passed"] is not True:
        claim_path = config.evidence_dir / "DoneClaim.json"
        claim = _mapping(json.loads(claim_path.read_text(encoding="utf-8")))
        claim["passed"] = False
        claim["failure"] = "current-run evidence bundle validation failed"
        claim["bundleValidation"] = bundle
        write_json(claim_path, claim)
        write_current_run_manifest(
            config.evidence_dir,
            config.repo_root,
            VIEWPORTS,
            capture_inputs=capture_input_evidence,
        )
        return False
    return passed


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}
