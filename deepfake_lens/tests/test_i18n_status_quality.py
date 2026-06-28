from __future__ import annotations

import json
import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import deepfake_lens.webapp_i18n as webapp_i18n
import deepfake_lens.webapp_index as webapp_index
from deepfake_lens.webapp_index import index_html


REQUIRED_STATUS_TOKENS = (
    "local-first",
    "candidate-unvalidated",
    "verification required",
    "analysis pending",
    "hash/check pending",
    "detector output requires review",
    "export draft",
    "report not court-ready until reviewed",
)

FORBIDDEN_CERTAINTY_WORDING = (
    "deepfake proven",
    "fake confirmed",
    "authentic confirmed",
    "forensically proven",
    "court-certified",
    "legally admissible",
    "guaranteed integrity",
    "automated court-grade verification",
    "fully verified",
)

KOREAN_RISK_ONLY_LABELS = ("높음", "주의", "판단 어려움", "낮음")
APP_I18N_PATH = Path("deepfake_lens/webapp_index_app_i18n.js")


class _OptionTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._current_select = ""
        self._inside_option = False
        self._current_text: list[str] = []
        self.risk_filter_options: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "select":
            self._current_select = attributes.get("id", "")
        if tag == "option" and self._current_select == "risk-filter":
            self._inside_option = True
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._inside_option:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "option" and self._inside_option:
            self.risk_filter_options.append("".join(self._current_text).strip())
            self._inside_option = False
        if tag == "select":
            self._current_select = ""


def _risk_filter_options(html: str) -> tuple[str, ...]:
    parser = _OptionTextParser()
    parser.feed(html.split("<script>", 1)[0])
    return tuple(parser.risk_filter_options)


def _runtime_i18n_script(html: str) -> str:
    runtime_js = html.split("<script>", 1)[1].split("</script>", 1)[0]
    return runtime_js.split("    const sessionToken", 1)[0]


def _node_eval(script: str) -> dict[str, str | list[str]]:
    completed = subprocess.run(
        ["node", "-"],
        capture_output=True,
        input=script,
        text=True,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr)
    return json.loads(completed.stdout)


class I18nStatusQualityTests(unittest.TestCase):
    def test_english_initial_risk_filter_uses_english_visible_labels(self) -> None:
        # Given: the English initial DOM is rendered before any runtime language switch.
        html = index_html("task-token", language="en")

        # When: the visible risk-filter options are read from the static DOM.
        options = _risk_filter_options(html)

        # Then: Korean-only labels are not exposed in the English UI.
        for label in KOREAN_RISK_ONLY_LABELS:
            self.assertNotIn(label, options)
        self.assertEqual(("all risks", "high", "medium", "unknown", "low"), options)

    def test_korean_initial_risk_filter_uses_localized_visible_labels(self) -> None:
        # Given: the Korean initial DOM is rendered before any runtime language switch.
        html = index_html("task-token", language="ko")

        # When: the visible risk-filter options are read from the static DOM.
        options = _risk_filter_options(html)

        # Then: the localized labels are visible and line-wrap friendly.
        for label in ("전체 위험", *KOREAN_RISK_ONLY_LABELS):
            self.assertIn(label, options)

    def test_python_status_and_risk_source_of_truth_covers_languages(self) -> None:
        # Given: status and risk labels are centralized in Python.
        status_labels = webapp_i18n.STATUS_LABELS
        risk_labels = webapp_i18n.RISK_FILTER_OPTIONS

        # When: each required token is checked across language sources.
        for language in ("en", "ko"):
            with self.subTest(language=language):
                for token in REQUIRED_STATUS_TOKENS:
                    self.assertIn(token, status_labels[language])
                self.assertEqual(("all", "high", "medium", "unknown", "low"), tuple(risk_labels[language]))

        # Then: Korean status labels preserve the English operational token context.
        for token in REQUIRED_STATUS_TOKENS:
            self.assertNotEqual(token, status_labels["ko"][token])

    def test_runtime_i18n_script_has_no_duplicate_risk_label_fallback_source(self) -> None:
        # Given: risk labels and values are injected from Python at render time.
        app_i18n_js = APP_I18N_PATH.read_text(encoding="utf-8")

        # When / Then: the JS bootstrap must not carry a duplicate fallback table.
        self.assertNotIn("en: {all:", app_i18n_js)
        self.assertNotIn("ko: {all:", app_i18n_js)
        self.assertNotIn("const riskFilterValues = globalThis.DEEPFAKE_LENS_I18N_RISK_FILTER_VALUES || {\n      all:", app_i18n_js)

    def test_runtime_status_and_risk_options_use_injected_python_globals(self) -> None:
        # Given: Python renders sentinel i18n globals that differ from built-in labels.
        status_labels = {
            "en": {"analysis pending": "analysis pending"},
            "ko": {"analysis pending": "주입 상태"},
        }
        risk_options = {
            "en": {"all": "Injected all", "high": "Injected high", "medium": "Injected medium", "unknown": "Injected unknown", "low": "Injected low"},
            "ko": {"all": "주입 전체", "high": "주입 높음", "medium": "주입 주의", "unknown": "주입 모름", "low": "주입 낮음"},
        }
        risk_values = {"all": "", "high": "H_SENTINEL", "medium": "M_SENTINEL", "unknown": "U_SENTINEL", "low": "L_SENTINEL"}

        with (
            mock.patch.object(webapp_index, "STATUS_LABELS", status_labels),
            mock.patch.object(webapp_index, "RISK_FILTER_OPTIONS", risk_options),
            mock.patch.object(webapp_index, "RISK_FILTER_VALUES", risk_values),
        ):
            runtime_i18n = _runtime_i18n_script(index_html("task-token", language="en"))

        # When: the generated runtime i18n script applies Korean language state.
        result = _node_eval(
            f"""
globalThis.window = {{
  location: {{search: '', href: 'https://example.test/'}},
  history: {{replaceState() {{}}}},
}};
const document = {{
  documentElement: {{dataset: {{defaultLanguage: 'en'}}, lang: 'en'}},
  title: '',
  riskFilter: {{value: 'M_SENTINEL', innerHTML: ''}},
  statusTargets: [{{dataset: {{statusToken: 'analysis pending', statusPrefix: 'state:'}}, textContent: ''}}],
  querySelector(selector) {{
    return selector === '#risk-filter' ? this.riskFilter : null;
  }},
  querySelectorAll(selector) {{
    if (selector === '[data-status-token]') return this.statusTargets;
    return [];
  }},
}};
globalThis.document = document;
{runtime_i18n}
function esc(value) {{
  return String(value).replace(/[&<>"']/g, (ch) => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;', "'":'&#39;'}}[ch]));
}}
setLanguage('ko', {{syncUrl: false}});
const optionLabels = [...document.riskFilter.innerHTML.matchAll(/<option [^>]*>(.*?)<\\/option>/g)].map((match) => match[1]);
const selectedOptions = [...document.riskFilter.innerHTML.matchAll(/<option ([^>]*)>/g)]
  .filter((match) => match[1].includes(' selected'))
  .map((match) => match[1]);
console.log(JSON.stringify({{
  status: document.statusTargets[0].textContent,
  options: optionLabels,
  selectedOptions,
}}));
"""
        )

        # Then: runtime status text and options come from injected Python data.
        self.assertEqual("state: analysis pending / 주입 상태", result["status"])
        self.assertEqual(["주입 전체", "주입 높음", "주입 주의", "주입 모름", "주입 낮음"], result["options"])
        self.assertEqual(['value="M_SENTINEL" data-risk-option="medium" selected'], result["selectedOptions"])

    def test_rendered_runtime_js_contains_required_tokens_and_no_certainty_wording(self) -> None:
        # Given: runtime JS is rendered from the webapp entrypoint.
        runtime_js = index_html("task-token", language="en").split("<script>", 1)[1]

        # When: the runtime constants are inspected.
        self.assertIn("DEEPFAKE_LENS_I18N_STATUS_LABELS", runtime_js)
        self.assertIn("DEEPFAKE_LENS_I18N_RISK_FILTER_OPTIONS", runtime_js)

        # Then: all required tokens are available at runtime without forbidden certainty wording.
        for token in REQUIRED_STATUS_TOKENS:
            self.assertIn(token, runtime_js)
        lowered_runtime = runtime_js.lower()
        for phrase in FORBIDDEN_CERTAINTY_WORDING:
            self.assertNotIn(phrase, lowered_runtime)

    def test_runtime_status_tokens_match_python_source_of_truth(self) -> None:
        # Given: Python owns the status token source and the rendered JS consumes it.
        runtime_js = index_html("task-token", language="en").split("<script>", 1)[1]
        status_tokens = set(webapp_i18n.STATUS_LABELS["en"]) | set(webapp_i18n.STATUS_LABELS["ko"])
        template_tokens = set(re.findall(r'data-status-token="([^"]+)"', Path("deepfake_lens/webapp_index.html").read_text(encoding="utf-8")))

        # When / Then: template tokens and runtime source tokens have parity.
        self.assertEqual(status_tokens, template_tokens | {"export draft ready"})
        for token in status_tokens:
            self.assertIn(token, runtime_js)


if __name__ == "__main__":
    unittest.main()
