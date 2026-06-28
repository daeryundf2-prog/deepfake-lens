from __future__ import annotations

import json
import subprocess
import unittest

from deepfake_lens.webapp_index import index_html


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


def runtime_claim_status_probe() -> dict[str, object]:
    runtime_js = index_html("task-token", language="en").split("<script>", 1)[1].split("</script>", 1)[0]
    return _node_eval("\n".join((
        "const vm = require('vm');",
        f"const runtimeJs = {json.dumps(runtime_js)};",
        "const elements = new Map();",
        "function makeElement(selector) {",
        "  return {",
        "    selector,",
        "    textContent: '',",
        "    innerHTML: '',",
        "    value: '',",
        "    content: 'task-token',",
        "    dataset: {},",
        "    attributes: {},",
        "    handlers: {},",
        "    addEventListener(name, callback) { this.handlers[name] = callback; },",
        "    setAttribute(name, value) { this.attributes[name] = String(value); },",
        "    querySelector(child) { return element(`${selector} ${child}`); },",
        "    click() { if (this.handlers.click) this.handlers.click({preventDefault() {}}); },",
        "  };",
        "}",
        "function element(selector) {",
        "  if (!elements.has(selector)) elements.set(selector, makeElement(selector));",
        "  return elements.get(selector);",
        "}",
        "const englishButton = element('[data-lang-option=en]');",
        "englishButton.dataset.langOption = 'en';",
        "const koreanButton = element('[data-lang-option=ko]');",
        "koreanButton.dataset.langOption = 'ko';",
        "element('#risk-filter').value = '';",
        "const document = {",
        "  title: '',",
        "  documentElement: {dataset: {defaultLanguage: 'en', activeLanguage: 'en'}, lang: 'en'},",
        "  querySelector(selector) { return element(selector); },",
        "  querySelectorAll(selector) {",
        "    if (selector === '[data-lang-option]') return [englishButton, koreanButton];",
        "    if (selector === '[data-status-token]') return Array.from(elements.values()).filter((row) => row.dataset.statusToken);",
        "    if (selector === '[data-i18n]' || selector === '[data-i18n-aria-label]' || selector === '.tab' || selector === '.panel') return [];",
        "    return [];",
        "  },",
        "};",
        "const context = {",
        "  console,",
        "  document,",
        "  window: {location: {search: '', href: 'https://example.test/'}, history: {replaceState() {}}},",
        "  URL,",
        "  URLSearchParams,",
        "  FormData: function FormData() { this.entries = function* entries() {}; },",
        "  fetch: async () => ({json: async () => ({})}),",
        "  setTimeout(callback) { callback(); return 0; },",
        "  clearTimeout() {},",
        "};",
        "context.globalThis = context;",
        "vm.createContext(context);",
        "vm.runInContext(runtimeJs, context);",
        "const resultPayload = {",
        "  status: 'complete',",
        "  saved_to: 'case-result.json',",
        "  summary: {total: 2, high: 1, medium: 1, unknown: 0},",
        "  claim_honesty: {",
        "    version: 'task10',",
        "    detector_lanes: [{lane: 'image', status: 'candidate_signal'}],",
        "    unsupported_lanes: ['audio'],",
        "    claim_boundary: {version: 'task10', claim_strength_level: 'candidate_signal', sample_only_lanes: ['video'], why_not_stronger: ['expert review required']},",
        "  },",
        "  claim_consistency: {",
        "    version: 'task10',",
        "    claim_level: 'candidate_signal',",
        "    why_not_stronger: ['verification required before stronger claim'],",
        "    missing_evidence: ['source provenance'],",
        "    strong_claim_gates: ['expert_review_required'],",
        "    hashes: {file_sha256: 'abc', normalized_analysis_hash: 'def'},",
        "    evidence: {thresholds: {high: 0.8}, metadata: {present: false}, provenance_watermark_result: {status: 'missing'}, limitations: ['source hint requires review']},",
        "    support_artifacts: [{name: 'scan.json', role: 'analysis_output'}],",
        "  },",
        "};",
        "context.renderSummary({});",
        "const emptyText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
        "context.renderSummary(resultPayload);",
        "const englishText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
        "koreanButton.click();",
        "const koreanText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
        "const forbidden = ['final verdict', 'fake confirmed', 'authentic confirmed', 'deepfake proven', 'legally admissible', 'court-certified', 'fully verified'];",
        "const combined = `${emptyText}\\n${englishText}\\n${koreanText}`.toLowerCase();",
        "const qa = {",
        "  runtime_en_after_data_change_has_review_required: englishText.includes('verification required') && englishText.includes('detector output requires review'),",
        "  runtime_ko_after_toggle_has_review_required: koreanText.includes('verification required / 검증 필요') && koreanText.includes('detector output requires review / 탐지기 출력 검토 필요'),",
        "  no_final_verdict_terms: forbidden.every((term) => !combined.includes(term)),",
        "  status_panels_distinct: ['#decision-state', '#analysis-state', '#verification-state', '#report-state'].every((selector) => element(selector).dataset.statusToken) && element('#verification-state').dataset.statusToken === 'verification required' && element('#report-state').dataset.statusToken === 'report not court-ready until reviewed',",
        "  analysis_pending_or_output_requires_review: emptyText.includes('analysis pending') && englishText.includes('detector output requires review'),",
        "  language_toggle_preserves_required_statuses: koreanText.includes('claim boundary / 클레임 경계') && koreanText.includes('claim_consistency / 클레임 일관성') && koreanText.includes('verification required / 검증 필요') && koreanText.includes('report not court-ready until reviewed / 전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다'),",
        "};",
        "console.log(JSON.stringify({qa, englishText, koreanText}));",
    )))


class WebappRuntimeClaimStatusTask10Tests(unittest.TestCase):
    def test_runtime_claim_and_status_panels_stay_conservative_after_data_and_language_changes(self) -> None:
        result = runtime_claim_status_probe()
        qa = result["qa"]
        if not isinstance(qa, dict):
            raise AssertionError("expected runtime QA mapping")

        for key in (
            "runtime_en_after_data_change_has_review_required",
            "runtime_ko_after_toggle_has_review_required",
            "no_final_verdict_terms",
            "status_panels_distinct",
            "analysis_pending_or_output_requires_review",
            "language_toggle_preserves_required_statuses",
        ):
            with self.subTest(key=key):
                self.assertTrue(qa[key])


if __name__ == "__main__":
    unittest.main()
