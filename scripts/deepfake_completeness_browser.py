from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Final, Protocol


REPO_ROOT: Final = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.json_types import int_value, object_list, object_value
from scripts.deepfake_completeness_runtime import assert_no_runtime_residue, cleanup_runtime


VIEWPORTS: Final[tuple[tuple[int, int], ...]] = ((375, 812), (768, 900), (1280, 900))
CONSOLE_ERROR_TOKENS: Final = ("[error]", "Uncaught", "TypeError", "ReferenceError")
LAYOUT_SCRIPT: Final = (
    "({"
    "pageHorizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,"
    "scrollWidth: document.documentElement.scrollWidth,"
    "clientWidth: document.documentElement.clientWidth,"
    "innerWidth: window.innerWidth,"
    "lang: document.documentElement.lang,"
    "activeLanguage: document.documentElement.dataset.activeLanguage,"
    "hasEvidenceSource: document.body.innerText.includes('Evidence source'),"
    "hasCandidates: document.body.innerText.includes('Media / video candidates'),"
    "hasAnalysis: document.body.innerText.includes('Analysis status'),"
    "hasVerification: document.body.innerText.includes('Verification status'),"
    "hasExport: document.body.innerText.includes('Export'),"
    "hasReport: document.body.innerText.includes('Report'),"
    "hasCourtNotReady: document.body.innerText.includes('report not court-ready until reviewed'),"
    "hasCandidateSignal: document.body.innerText.includes('candidate signal'),"
    "buttons: [...document.querySelectorAll('button')].map((b) => ({"
    "text: b.innerText, type: b.getAttribute('type'), form: b.form ? b.form.id : null,"
    "visible: Boolean(b.offsetParent)"
    "}))"
    "})"
)
VIEWPORT_HELPER_JS: Final = "\n".join(
    (
        "const width = Number(process.argv[2]);",
        "const height = Number(process.argv[3]);",
        "const port = process.env.CDP_PORT || '9222';",
        "const tabs = await fetch(`http://127.0.0.1:${port}/json/list`).then((r) => r.json());",
        "const tab = tabs.find((item) => item.type === 'page' && String(item.url || '').includes('127.0.0.1:8765')) || tabs.find((item) => item.type === 'page');",
        "if (!tab || !tab.webSocketDebuggerUrl) { console.error('No page websocket found'); process.exit(1); }",
        "const ws = new WebSocket(tab.webSocketDebuggerUrl);",
        "let nextId = 1;",
        "const pending = new Map();",
        "function send(method, params = {}) {",
        "  const id = nextId++;",
        "  ws.send(JSON.stringify({ id, method, params }));",
        "  return new Promise((resolve, reject) => { pending.set(id, { resolve, reject, method }); });",
        "}",
        "ws.onmessage = (event) => {",
        "  const message = JSON.parse(event.data);",
        "  if (!message.id || !pending.has(message.id)) return;",
        "  const entry = pending.get(message.id);",
        "  pending.delete(message.id);",
        "  if (message.error) entry.reject(new Error(`${entry.method}: ${message.error.message}`));",
        "  else entry.resolve(message.result || {});",
        "};",
        "await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });",
        "await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width <= 500 });",
        "await send('Emulation.setTouchEmulationEnabled', { enabled: width <= 500 });",
        "await send('Runtime.evaluate', { expression: `window.dispatchEvent(new Event('resize')); true` });",
        "ws.close();",
        "console.log(JSON.stringify({ width, height, tabId: tab.id, url: tab.url }));",
    )
)


class BundleLikePaths(Protocol):
    @property
    def folder(self) -> Path: ...

    @property
    def out(self) -> Path: ...

    @property
    def evidence_root(self) -> Path: ...

    @property
    def browser_dir(self) -> Path: ...


class BrowserCommandError(RuntimeError):
    def __init__(self, command: list[str], returncode: int, output_path: Path | None) -> None:
        target = f" see {output_path}" if output_path is not None else ""
        super().__init__(f"command failed ({returncode}): {' '.join(command)}{target}")


def command_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_logged(command: list[str], output_path: Path) -> None:
    print("Running: " + " ".join(command), flush=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output:
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=command_env(),
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if completed.returncode != 0:
        raise BrowserCommandError(command, completed.returncode, output_path)


def copy_screenshot_png(screenshot_json: Path, destination: Path) -> None:
    payload = object_value(json.loads(screenshot_json.read_text(encoding="utf-8")))
    raw_path = payload.get("path")
    if not isinstance(raw_path, str) or not raw_path:
        raise AssertionError(f"screenshot JSON missing path: {screenshot_json}")
    source = Path(raw_path)
    if not source.is_file():
        raise AssertionError(f"screenshot path does not exist: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def validate_browser_layouts(browser_dir: Path) -> None:
    bad: list[str] = []
    for width, _height in VIEWPORTS:
        layout = object_value(json.loads((browser_dir / f"final-{width}-layout.json").read_text(encoding="utf-8")))
        console = (browser_dir / f"final-{width}-console.txt").read_text(encoding="utf-8")
        if bool(layout.get("pageHorizontalOverflow")):
            bad.append(f"{width}:overflow")
        if int_value(layout.get("clientWidth")) != width:
            bad.append(f"{width}:clientWidth={layout.get('clientWidth')}")
        for key in ("hasEvidenceSource", "hasCandidates", "hasAnalysis", "hasVerification", "hasExport", "hasReport"):
            if not bool(layout.get(key)):
                bad.append(f"{width}:missing-{key}")
        for button in object_list(layout.get("buttons")):
            button_payload = object_value(button)
            if not str(button_payload.get("type") or ""):
                bad.append(f"{width}:missing-button-type")
        if any(token in console for token in CONSOLE_ERROR_TOKENS):
            bad.append(f"{width}:console-error")
    if bad:
        raise AssertionError(", ".join(bad))


def run_browser_qa(paths: BundleLikePaths, *, headed: bool) -> None:
    if shutil.which("agbrowse") is None:
        raise AssertionError("agbrowse is required for browser QA")
    paths.browser_dir.mkdir(parents=True, exist_ok=True)
    assert_no_runtime_residue(paths.browser_dir / "preflight-runtime-residue.txt")
    server_proc = start_server(paths)
    try:
        wait_for_server(paths)
        start_command = ["agbrowse", "start"]
        if headed:
            start_command.append("--headed")
        run_logged(start_command, paths.browser_dir / "final-agbrowse-start.txt")
        helper = write_viewport_helper(paths.browser_dir)
        for width, height in VIEWPORTS:
            capture_viewport(paths, helper, width, height)
        run_language_toggle(paths)
        validate_browser_layouts(paths.browser_dir)
        (paths.evidence_root / "task-11-layout-assert.txt").write_text("APPROVE\n", encoding="utf-8")
    finally:
        residue = cleanup_runtime(paths, server_proc)
    if residue:
        raise AssertionError("runtime residue remains after bundle cleanup: " + "; ".join(residue))


def start_server(paths: BundleLikePaths) -> subprocess.Popen[bytes]:
    log_handle = (paths.browser_dir / "final-server.log").open("wb")
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "deepfake_lens", "web", "--folder", str(paths.folder), "--host", "127.0.0.1", "--port", "8765"],
            cwd=REPO_ROOT,
            env=command_env(),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
    finally:
        log_handle.close()
    (paths.browser_dir / "final-server.pid").write_text(str(process.pid), encoding="utf-8")
    return process


def wait_for_server(paths: BundleLikePaths) -> None:
    url = "http://127.0.0.1:8765/?lang=ko"
    for _attempt in range(15):
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    (paths.browser_dir / "final-server-ready.txt").write_text(f"ready {url}\n", encoding="utf-8")
                    return
        except (TimeoutError, urllib.error.URLError, OSError):
            time.sleep(1)
    (paths.browser_dir / "final-server-ready.txt").write_text(f"not-ready {url}\n", encoding="utf-8")
    raise AssertionError(f"local server did not become ready: {url}")


def write_viewport_helper(browser_dir: Path) -> Path:
    helper = browser_dir / "set_viewport.mjs"
    helper.write_text(VIEWPORT_HELPER_JS + "\n", encoding="utf-8")
    return helper


def capture_viewport(paths: BundleLikePaths, helper: Path, width: int, height: int) -> None:
    run_logged(["agbrowse", "resize", str(width), str(height)], paths.browser_dir / f"final-{width}-resize.txt")
    run_logged(["agbrowse", "navigate", "http://127.0.0.1:8765/?lang=ko", "--wait-until", "load", "--timeout", "60000"], paths.browser_dir / f"final-{width}-navigate.txt")
    run_logged(["node", str(helper), str(width), str(height)], paths.browser_dir / f"final-{width}-cdp-viewport.json")
    run_logged(["agbrowse", "snapshot", "--interactive", "--max-nodes", "220"], paths.browser_dir / f"final-{width}-snapshot.txt")
    screenshot_json = paths.browser_dir / f"final-{width}-screenshot.json"
    run_logged(["agbrowse", "screenshot", "--json"], screenshot_json)
    copy_screenshot_png(screenshot_json, paths.browser_dir / f"final-{width}.png")
    run_logged(["agbrowse", "console", "--duration", "1000"], paths.browser_dir / f"final-{width}-console.txt")
    run_logged(["agbrowse", "evaluate", LAYOUT_SCRIPT], paths.browser_dir / f"final-{width}-layout.json")


def run_language_toggle(paths: BundleLikePaths) -> None:
    run_logged(["agbrowse", "navigate", "http://127.0.0.1:8765/", "--wait-until", "load", "--timeout", "60000"], paths.browser_dir / "final-toggle-navigate.txt")
    run_logged(
        ["agbrowse", "evaluate", "(() => { const button = document.querySelector('[data-lang-option=ko]'); button.click(); return {lang: document.documentElement.lang, activeLanguage: document.documentElement.dataset.activeLanguage, pressed: button.getAttribute('aria-pressed')}; })()"],
        paths.browser_dir / "final-toggle-ko.json",
    )
