from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

from deepfake_lens.claim_status_contract import FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES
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
    runtime_js = (
        index_html("task-token", language="en")
        .split("<script>", 1)[1]
        .split("</script>", 1)[0]
    )
    forbidden_terms = json.dumps(
        ("final verdict", *FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES)
    )
    return _node_eval(
        "\n".join(
            (
                "const vm = require('vm');",
                f"const runtimeJs = {json.dumps(runtime_js)};",
                "const elements = new Map();",
                "const rootClasses = new Set();",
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
                "    insertAdjacentHTML(position, html) { this.innerHTML += html; },",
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
                "  documentElement: {",
                "    dataset: {defaultLanguage: 'en', activeLanguage: 'en'},",
                "    lang: 'en',",
                "    classList: {",
                "      add(name) { rootClasses.add(name); },",
                "      remove(name) { rootClasses.delete(name); },",
                "      contains(name) { return rootClasses.has(name); },",
                "      toggle(name, force) { if (force) rootClasses.add(name); else rootClasses.delete(name); return force; },",
                "    },",
                "  },",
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
                "  summary: {total: 1, high: 0, medium: 0, unknown: 0, low: 1},",
                "  items: [{path: 'README.md', status: 'analyzed', result: {band: 'low', band_label: '낮음', score: 24, source_attribution_label: '출처 단서 없음', source_guess: {label: '출처 단서 없음', confidence: 'unknown'}}}],",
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
                "const emptyHasReviewData = rootClasses.has('has-review-data');",
                "const emptyText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
                "vm.runInContext(`lastItems = ${JSON.stringify(resultPayload.items)}; renderRows();`, context);",
                "context.renderSummary(resultPayload);",
                "const populatedHasReviewData = rootClasses.has('has-review-data');",
                "const englishRows = element('#rows').innerHTML;",
                "const englishText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
                "koreanButton.click();",
                "const koreanRows = element('#rows').innerHTML;",
                "const koreanText = Array.from(elements.values()).map((row) => `${row.textContent} ${row.innerHTML}`).join('\\n');",
                f"const forbidden = {forbidden_terms};",
                "const combined = `${emptyText}\\n${englishText}\\n${koreanText}`.toLowerCase();",
                "const qa = {",
                "  runtime_en_after_data_change_has_review_required: englishText.includes('verification required') && englishText.includes('detector output requires review'),",
                "  runtime_ko_after_toggle_has_review_required: koreanText.includes('verification required / 검증 필요') && koreanText.includes('detector output requires review / 탐지기 출력 전문가 검토 필요'),",
                "  no_final_verdict_terms: forbidden.every((term) => !combined.includes(term.toLowerCase())),",
                "  status_panels_distinct: ['#decision-state', '#analysis-state', '#verification-state', '#report-state'].every((selector) => element(selector).dataset.statusToken) && element('#verification-state').dataset.statusToken === 'verification required' && element('#report-state').dataset.statusToken === 'report not court-ready until reviewed',",
                "  analysis_pending_or_output_requires_review: emptyText.includes('analysis pending') && englishText.includes('detector output requires review'),",
                "  language_toggle_preserves_required_statuses: koreanText.includes('claim boundary / 클레임 경계') && koreanText.includes('claim_consistency / 클레임 일관성') && koreanText.includes('verification required / 검증 필요') && koreanText.includes('report not court-ready until reviewed / 전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다'),",
                "  post_scan_compact_state_tracks_review_data: !emptyHasReviewData && populatedHasReviewData,",
                "  english_rows_use_stable_localized_labels: englishRows.includes('>low</td>') && englishRows.includes('>No source clue<br>') && !englishRows.includes('낮음') && !englishRows.includes('출처 단서 없음'),",
                "  language_toggle_rerenders_localized_rows: koreanRows.includes('>낮음</td>') && koreanRows.includes('>출처 단서 없음<br>') && koreanRows !== englishRows,",
                "  completed_outcome_replaces_pending: element('#decision-count').textContent === '낮음=1 · 점수=24' && element('.workbench-head .status-strip .status-chip.review').dataset.statusToken === 'detector output requires review' && element('.operator-flow-item:nth-child(4) strong').dataset.statusToken === 'detector output requires review',",
                "};",
                "console.log(JSON.stringify({qa, englishText, koreanText, englishRows, koreanRows}));",
            )
        )
    )


class WebappRuntimeClaimStatusTask10Tests(unittest.TestCase):
    def test_post_scan_compact_css_prioritizes_decision_and_candidates_on_narrow_screens(
        self,
    ) -> None:
        # Given: the narrow-screen remediation stylesheet is loaded after base styles.
        css = Path("deepfake_lens/webapp_index_style_remediation.css").read_text(
            encoding="utf-8"
        )

        # When / Then: review-data state compacts duplicates and moves the decision path
        # ahead of source controls without changing the empty-state order.
        self.assertRegex(
            css,
            re.compile(
                r"@media \(max-width: 1024px\).*?html\.has-review-data .*?\.decision-panel\s*\{[^}]*order:\s*1;.*?html\.has-review-data .*?\.queue-panel\s*\{[^}]*order:\s*2;.*?html\.has-review-data .*?\.source-panel\s*\{[^}]*order:\s*3;",
                re.DOTALL,
            ),
        )
        self.assertIn("html.has-review-data .operator-flow-item strong", css)
        self.assertIn("html.has-review-data .workbench-head", css)
        self.assertRegex(
            css,
            re.compile(
                r"@media \(max-width: 640px\).*?\.operator-flow-action\s*\{[^}]*min-height:\s*44px;",
                re.DOTALL,
            ),
        )
        self.assertIn(
            'html[lang="ko"].has-review-data .panel-title-row .status-chip',
            css,
        )

    def test_runtime_claim_and_status_panels_stay_conservative_after_data_and_language_changes(
        self,
    ) -> None:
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
            "post_scan_compact_state_tracks_review_data",
            "english_rows_use_stable_localized_labels",
            "language_toggle_rerenders_localized_rows",
            "completed_outcome_replaces_pending",
        ):
            with self.subTest(key=key):
                self.assertTrue(qa[key])


if __name__ == "__main__":
    unittest.main()
