from __future__ import annotations

import json
from pathlib import Path
from typing import Final, Protocol

from scripts.headed_agbrowse_qa_artifacts import classify_console
from scripts.headed_agbrowse_qa_artifacts import layout_failures
from scripts.headed_agbrowse_qa_artifacts import validate_claim_evidence
from scripts.headed_agbrowse_qa_artifacts import validate_language_state
from scripts.headed_agbrowse_qa_artifacts import write_json
from scripts.headed_agbrowse_qa_evidence import copy_owned_screenshot
from scripts.headed_agbrowse_qa_session import write_interaction
from scripts.headed_agbrowse_qa_types import CommandRunner
from scripts.headed_agbrowse_qa_types import QaCommandError
from scripts.headed_agbrowse_qa_types import QaConfig
from scripts.headed_agbrowse_qa_types import find_ref


SCAN_RESULT_SCRIPT: Final = (
    "({job:document.querySelector('#job').textContent,"
    "candidateCount:Number(document.querySelector('#candidate-count').textContent),"
    "candidate:document.querySelector('#candidate-state').textContent,"
    "analysis:document.querySelector('#analysis-state').textContent,"
    "verification:document.querySelector('#verification-state').textContent,"
    "export:document.querySelector('#export-state').textContent,"
    "report:document.querySelector('#report-state').textContent,"
    "rows:document.querySelectorAll('#rows tr').length})"
)
LANGUAGE_SCRIPT: Final = (
    "({lang:document.documentElement.lang,"
    "activeLanguage:document.documentElement.dataset.activeLanguage,"
    "enPressed:document.querySelector('[data-lang-option=en]').getAttribute('aria-pressed'),"
    "koPressed:document.querySelector('[data-lang-option=ko]').getAttribute('aria-pressed'),"
    "candidate:document.querySelector('#candidate-state').textContent,"
    "analysis:document.querySelector('#analysis-state').textContent,"
    "verification:document.querySelector('#verification-state').textContent,"
    "resultRows:[...document.querySelectorAll('#rows tr')].map((row)=>({"
    "riskCell:(row.querySelector('td:nth-child(1)')?.textContent||'').trim(),"
    "sourceCell:(row.querySelector('td:nth-child(5)')?.textContent||'').trim()}))})"
)


class JsonRunner(Protocol):
    def json(self, command: list[str]) -> dict[str, object]: ...


def scan_wait_script(timeout_ms: int) -> str:
    return f"""(async () => {{
const timeoutMs = {timeout_ms};
const startedAt = Date.now();
let attempts = 0;
const state = () => ({{
  job: document.querySelector('#job').textContent.trim(),
  candidateCount: Number(document.querySelector('#candidate-count').textContent),
  rows: document.querySelectorAll('#rows tr').length,
}});
while (Date.now() - startedAt < timeoutMs) {{
  attempts += 1;
  const current = state();
  const match = /^job=\\S+\\s+([a-z_]+)$/i.exec(current.job);
  const jobStatus = match ? match[1].toLowerCase() : 'ambiguous';
  if (['failed', 'cancelled', 'error'].includes(jobStatus)) return {{terminal: 'error', jobStatus, attempts, elapsedMs: Date.now() - startedAt, ...current}};
  if (jobStatus === 'complete' && current.rows >= 1) return {{terminal: 'complete', jobStatus, attempts, elapsedMs: Date.now() - startedAt, ...current}};
  await new Promise((resolve) => setTimeout(resolve, Math.min(100, timeoutMs - (Date.now() - startedAt))));
}}
const finalState = state();
const finalMatch = /^job=\\S+\\s+([a-z_]+)$/i.exec(finalState.job);
return {{terminal: 'timeout', jobStatus: finalMatch ? finalMatch[1].toLowerCase() : 'ambiguous', attempts, elapsedMs: Date.now() - startedAt, ...finalState}};
}})()"""


def wait_for_scan(runner: JsonRunner, timeout_ms: int) -> dict[str, object]:
    state = runner.json(["agbrowse", "evaluate", scan_wait_script(timeout_ms)])
    terminal = state.get("terminal")
    if (
        terminal == "complete"
        and _structured_job_status(state) == "complete"
        and _integer(state.get("rows")) >= 1
    ):
        return state
    raise QaCommandError(f"scan wait failed: {json.dumps(state, ensure_ascii=False, sort_keys=True)}")


def capture_viewport(
    config: QaConfig,
    runner: CommandRunner,
    width: int,
    height: int,
) -> dict[str, object]:
    viewport_dir = config.evidence_dir / f"{width}x{height}"
    viewport_dir.mkdir(parents=True, exist_ok=True)
    _ = runner.run(
        ["agbrowse", "navigate", config.page_url, "--wait-until", "load", "--timeout", "60000"]
    )
    _ = runner.run(
        ["agbrowse", "resize", str(width), str(height)],
        viewport_dir / "resize.log",
    )
    _ = runner.run(
        [
            "node",
            str(config.repo_root / "scripts/headed_agbrowse_viewport.mjs"),
            str(config.cdp_port),
            str(width),
            str(height),
            config.origin,
        ],
        viewport_dir / "viewport-emulation.json",
    )
    _ = runner.run(
        ["agbrowse", "snapshot", "--max-nodes", "2000"],
        viewport_dir / "snapshot.txt",
    )
    actions = runner.run(
        ["agbrowse", "snapshot", "--interactive", "--max-nodes", "300"]
    )
    folder_ref = find_ref(actions, "textbox", ("Local folder", "로컬 폴더"))
    scan_ref = find_ref(actions, "button", ("Run local scan", "로컬 스캔 실행"))
    write_interaction(
        config,
        f"{width}x{height} type ref={folder_ref} selector=#scan-form [name=folder] value={config.fixture_folder}",
    )
    _ = runner.run(["agbrowse", "type", folder_ref, str(config.fixture_folder)])
    write_interaction(
        config,
        f"{width}x{height} click ref={scan_ref} selector=#scan-form button[type=submit]",
    )
    _ = runner.run(["agbrowse", "click", scan_ref])
    wait_state = wait_for_scan(runner, config.scan_timeout_ms)
    write_json(viewport_dir / "scan-wait.json", wait_state)
    _ = (viewport_dir / "scan-wait.log").write_text(
        json.dumps(wait_state, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    scan_result = runner.json(["agbrowse", "evaluate", SCAN_RESULT_SCRIPT])
    write_json(viewport_dir / "scan-result.json", scan_result)
    write_interaction(
        config,
        f"{width}x{height} scan result={json.dumps(scan_result, ensure_ascii=False, sort_keys=True)}",
    )
    _toggle_languages(config, runner, viewport_dir, width, height)
    _ = runner.run(
        ["agbrowse", "snapshot", "--interactive", "--max-nodes", "300"],
        viewport_dir / "snapshot-interactive.txt",
    )
    screenshot = runner.json(["agbrowse", "screenshot", "--json"])
    source = Path(str(screenshot.get("path", "")))
    capture = copy_owned_screenshot(
        source,
        runner.browser_home,
        viewport_dir / "screenshot.png",
        width,
        height,
    )
    write_json(viewport_dir / "screenshot-capture.json", capture)
    raw_console = runner.run(["agbrowse", "console", "--duration", "1000"])
    _ = (viewport_dir / "console.txt").write_text(raw_console + "\n", encoding="utf-8")
    console = classify_console(raw_console)
    write_json(viewport_dir / "console.json", console)
    layout_script = (
        config.repo_root / "scripts/headed_agbrowse_layout.js"
    ).read_text(encoding="utf-8")
    layout = runner.json(["agbrowse", "evaluate", layout_script])
    claims = _mapping(layout.get("claims"))
    claims.update(validate_claim_evidence(_mapping(layout.get("claimEvidence"))))
    layout["claims"] = claims
    write_json(viewport_dir / "layout.json", layout)
    failures = list(layout_failures(layout))
    if _mapping(layout.get("viewport")) != {"width": width, "height": height}:
        failures.append("viewport-mismatch")
    if console.get("passed") is not True:
        failures.append("unclassified-console-errors")
    if _integer(scan_result.get("candidateCount")) < 1 or _integer(scan_result.get("rows")) < 1:
        failures.append("sample-scan-no-reviewable-candidate")
    return {"passed": not failures, "failures": failures, "scan": scan_result}


def _toggle_languages(
    config: QaConfig,
    runner: CommandRunner,
    viewport_dir: Path,
    width: int,
    height: int,
) -> None:
    other = "en" if config.language == "ko" else "ko"
    for language in (other, config.language):
        actions = runner.run(
            ["agbrowse", "snapshot", "--interactive", "--max-nodes", "300"]
        )
        label = "EN" if language == "en" else "한국어"
        ref = find_ref(actions, "button", (label,))
        write_interaction(
            config,
            f"{width}x{height} click ref={ref} selector=[data-lang-option={language}]",
        )
        _ = runner.run(["agbrowse", "click", ref])
        language_state = runner.json(["agbrowse", "evaluate", LANGUAGE_SCRIPT])
        language_failures = validate_language_state(language_state, language)
        if language_failures:
            raise QaCommandError(
                f"language toggle failed ({', '.join(language_failures)}): {language_state}"
            )
        write_json(viewport_dir / f"language-{language}.json", language_state)
        _ = runner.run(
            ["agbrowse", "snapshot", "--max-nodes", "2000"],
            viewport_dir / f"snapshot-{language}.txt",
        )


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _integer(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return 0


def _structured_job_status(state: dict[str, object]) -> str:
    status = state.get("jobStatus")
    if isinstance(status, str):
        return status
    job_parts = str(state.get("job", "")).strip().lower().split()
    return job_parts[-1] if job_parts and job_parts[-1] == "complete" else "ambiguous"
