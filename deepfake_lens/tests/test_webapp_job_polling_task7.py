from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path


def _node_eval(script: str) -> dict[str, object]:
    completed = subprocess.run(
        ["node", "-"],
        capture_output=True,
        input=script,
        text=True,
        timeout=10,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr)
    result = json.loads(completed.stdout)
    if not isinstance(result, dict):
        raise AssertionError(f"expected object result, got {type(result).__name__}")
    return result


def _job_polling_probe() -> dict[str, object]:
    root = Path(__file__).resolve().parents[1]
    status_js = (root / "webapp_index_app_status.js").read_text(encoding="utf-8")
    app_js = (root / "webapp_index_app.js").read_text(encoding="utf-8")
    return _node_eval("\n".join((
        "const vm = require('vm');",
        f"const statusJs = {json.dumps(status_js)};",
        f"const appJs = {json.dumps(app_js)};",
        "const elements = new Map();",
        "function element(selector) {",
        "  if (!elements.has(selector)) {",
        "    elements.set(selector, {",
        "      textContent: '',",
        "      innerHTML: '',",
        "      value: '',",
        "      content: 'task-token',",
        "      dataset: {},",
        "      addEventListener() {},",
        "      setAttribute() {},",
        "      querySelector(child) { return element(`${selector} ${child}`); },",
        "    });",
        "  }",
        "  return elements.get(selector);",
        "}",
        "const document = {",
        "  documentElement: {dataset: {defaultLanguage: 'en'}, lang: 'en', classList: {toggle() {}}},",
        "  querySelector(selector) { return element(selector); },",
        "  querySelectorAll() { return []; },",
        "};",
        "const context = {",
        "  console,",
        "  document,",
        "  window: {location: {search: '', href: 'https://example.test/'}, history: {replaceState() {}}},",
        "  FormData: function FormData() { this.entries = function* entries() {}; },",
        "  URLSearchParams,",
        "  setTimeout(callback) { callback(); return 0; },",
        "  clearTimeout() {},",
        "  initializeLanguage() {},",
        "  setLanguage() {},",
        "  translate(key) {",
        "    const labels = {",
        "      'decision.emptyCount': 'No media reviewed yet',",
        "      'decision.errorReason': 'Detector output requires review; verification required before any conclusion.',",
        "      'decision.reviewReason': 'Detector output requires review before any conclusion.',",
        "      'decision.pendingReason': 'Analysis pending; verification required before any conclusion.',",
        "      'table.noSignal': 'no candidate signal',",
        "      'claim.none': '-',",
        "      'claimConsistency.blockedNotApplicable': 'not applicable',",
        "      'claimConsistency.sourceHintFallback': 'source hint requires review',",
        "    };",
        "    return labels[key] || key;",
        "  },",
        "  summaryLabel(label) { return label; },",
        "  statusText(token, prefix = '') { return prefix ? `${prefix} ${token}` : token; },",
        "  renderStatusPhrase(target, token, prefix = '') { target.textContent = prefix ? `${prefix} ${token}` : token; },",
        "};",
        "context.globalThis = context;",
        "vm.createContext(context);",
        "vm.runInContext(`${statusJs}\\n${appJs}`, context);",
        "async function runCase(name, responses, options = {maxPolls: 3, pollIntervalMs: 0}) {",
        "  let polls = 0;",
        "  context.fetch = async () => {",
        "    const response = responses[Math.min(polls, responses.length - 1)];",
        "    polls += 1;",
        "    if (response && response.reject) throw new Error(response.reject);",
        "    return {json: async () => response};",
        "  };",
        "  const result = await context.waitForJob(`${name}-job`, options);",
        "  context.renderSummary(result);",
        "  context.setOutput(result);",
        "  return {",
        "    polls,",
        "    result,",
        "    jobText: document.querySelector('#job').textContent,",
        "    decisionState: document.querySelector('#decision-state').textContent,",
        "    analysisState: document.querySelector('#analysis-state').textContent,",
        "    verificationState: document.querySelector('#verification-state').textContent,",
        "    outputText: document.querySelector('#output').textContent,",
        "  };",
        "}",
        "(async () => {",
        "  const cases = {",
        "    complete: await runCase('complete', [{status: 'running'}, {status: 'complete', result: {items: [{path: 'media.png'}], summary: {total: 1, high: 1}}}]),",
        "    failed: await runCase('failed', [{status: 'failed', result: {items: [], summary: {}, error: 'scan failed'}}]),",
        "    cancelled: await runCase('cancelled', [{status: 'cancelled'}]),",
        "    unknown: await runCase('unknown', [{status: 'mystery'}]),",
        "    malformed: await runCase('malformed', [{id: 'malformed-job'}]),",
        "    api_error: await runCase('api-error', [{status: 'running'}, {status: 'failed', error: 'job not found'}]),",
        "    network: await runCase('network', [{reject: 'connection reset'}]),",
        "    timeout: await runCase('timeout', [{status: 'running'}], {maxPolls: 2, pollIntervalMs: 0}),",
        "  };",
        "  const conservative = Object.fromEntries(Object.entries(cases).map(([name, row]) => {",
        "    const serialized = JSON.stringify(row.result).toLowerCase();",
        "    return [name, serialized.includes('analysis pending') && serialized.includes('verification required') && serialized.includes('detector output requires review')];",
        "  }));",
        "  console.log(JSON.stringify({cases, conservative}));",
        "})().catch((error) => {",
        "  console.error(error && error.stack ? error.stack : String(error));",
        "  process.exit(1);",
        "});",
    )))


class WebappJobPollingTask7Tests(unittest.TestCase):
    def test_job_polling_returns_terminal_or_conservative_error_without_spinning(self) -> None:
        result = _job_polling_probe()
        cases = result["cases"]
        if not isinstance(cases, dict):
            raise AssertionError("expected case mapping from job polling probe")

        complete = cases["complete"]
        self.assertEqual(complete["polls"], 2)
        self.assertEqual(complete["result"]["summary"]["high"], 1)
        self.assertEqual(complete["analysisState"], "detector output requires review")
        self.assertEqual(cases["failed"]["result"]["error"], "scan failed")
        self.assertEqual(cases["cancelled"]["result"]["error"], "cancelled")

        for name in ("unknown", "malformed", "api_error", "network", "timeout"):
            row = cases[name]
            with self.subTest(name=name):
                self.assertLessEqual(row["polls"], 3)
                self.assertEqual(row["result"]["status"], "error")
                self.assertIn("error", row["result"])
                self.assertIn("analysis pending", row["outputText"])
                self.assertIn("verification required", row["outputText"])
                self.assertIn("detector output requires review", row["outputText"])
                self.assertIn("error:", row["jobText"])
                self.assertEqual(row["decisionState"], "analysis pending")
                self.assertEqual(row["analysisState"], "analysis pending")
                self.assertEqual(row["verificationState"], "verification required")

        conservative = result["conservative"]
        if not isinstance(conservative, dict):
            raise AssertionError("expected conservative mapping from job polling probe")
        for name in ("unknown", "malformed", "api_error", "network", "timeout"):
            self.assertTrue(conservative[name], name)


if __name__ == "__main__":
    unittest.main()
