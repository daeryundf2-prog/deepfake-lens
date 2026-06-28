from __future__ import annotations

import re
import unittest
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from deepfake_lens.webapp import _index_language
from deepfake_lens.webapp_i18n import MESSAGES, STATUS_LABELS
from deepfake_lens.webapp_index import index_html


@dataclass(frozen=True, slots=True)
class _Button:
    text: str
    attrs: dict[str, str]
    form_id: str | None


class _ButtonParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.buttons: list[_Button] = []
        self._form_id: str | None = None
        self._button_attrs: dict[str, str] | None = None
        self._button_form_id: str | None = None
        self._button_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        if tag == "form":
            self._form_id = attr_map.get("id")
        if tag == "button":
            self._button_attrs = attr_map
            self._button_form_id = self._form_id
            self._button_text = []

    def handle_data(self, data: str) -> None:
        if self._button_attrs is not None:
            self._button_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "button" and self._button_attrs is not None:
            text = "".join(self._button_text).strip()
            self.buttons.append(_Button(text=text, attrs=self._button_attrs, form_id=self._button_form_id))
            self._button_attrs = None
            self._button_form_id = None
            self._button_text = []
        if tag == "form":
            self._form_id = None


def _buttons(html: str) -> list[_Button]:
    parser = _ButtonParser()
    parser.feed(html)
    return parser.buttons


def _button_by_text(buttons: list[_Button], text: str) -> _Button:
    for button in buttons:
        if button.text == text:
            return button
    raise AssertionError(f"button not found: {text}")


def _button_by_attribute(buttons: list[_Button], name: str, value: str) -> _Button:
    for button in buttons:
        if button.attrs.get(name) == value:
            return button
    raise AssertionError(f"button not found: {name}={value}")


class WebappTask5Tests(unittest.TestCase):
    def test_index_html_uses_no_build_inline_style_and_script_pipeline(self) -> None:
        html = index_html("task-token", language="en")

        self.assertIn('<meta name="deepfake-lens-token" content="task-token">', html)
        self.assertIn("<style>", html)
        self.assertIn(":root {", html)
        self.assertIn("--surface-base", html)
        self.assertIn("<script>", html)
        self.assertIn("function initializeLanguage()", html)
        self.assertIn("document.querySelector('#scan-form').addEventListener('submit'", html)
        self.assertNotIn("__DEEPFAKE_LENS_", html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertNotIn('href="webapp_index', html)

    def test_index_html_renders_default_english_and_korean_query_state(self) -> None:
        english_html = index_html("task-token", language=_index_language(""))
        korean_html = index_html("task-token", language=_index_language("lang=ko"))

        self.assertEqual(_index_language("lang=KO"), "ko")
        self.assertEqual(_index_language("lang=fr"), "en")
        self.assertIn('<html lang="en" data-default-language="en" data-active-language="en">', english_html)
        self.assertIn('data-lang-option="en" aria-pressed="true"', english_html)
        self.assertIn('data-lang-option="ko" aria-pressed="false"', english_html)
        self.assertIn("Review evidence to decide whether media is a deepfake candidate, not a confirmed verdict.", english_html)

        initial_korean_dom = korean_html.split("<script>", 1)[0]
        self.assertIn('<html lang="ko" data-default-language="en" data-active-language="ko">', initial_korean_dom)
        self.assertIn('data-lang-option="en" aria-pressed="false"', initial_korean_dom)
        self.assertIn('data-lang-option="ko" aria-pressed="true"', initial_korean_dom)
        self.assertIn("딥페이크 후보 판별 근거", initial_korean_dom)
        self.assertIn("전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다", initial_korean_dom)
        self.assertNotIn("Review evidence to decide whether media is a deepfake candidate, not a confirmed verdict.", initial_korean_dom)

    def test_index_html_preserves_button_type_and_submit_semantics(self) -> None:
        buttons = _buttons(index_html("task-token", language="en"))

        english_toggle = _button_by_attribute(buttons, "data-lang-option", "en")
        korean_toggle = _button_by_attribute(buttons, "data-lang-option", "ko")
        scan_button = _button_by_text(buttons, "Run local scan")
        open_button = _button_by_text(buttons, "Open Result")
        download_button = _button_by_text(buttons, "Download Result")

        self.assertEqual(english_toggle.attrs["type"], "button")
        self.assertEqual(english_toggle.attrs["aria-pressed"], "true")
        self.assertEqual(korean_toggle.attrs["type"], "button")
        self.assertEqual(korean_toggle.attrs["aria-pressed"], "false")
        self.assertEqual(scan_button.form_id, "scan-form")
        self.assertEqual(scan_button.attrs["type"], "submit")
        self.assertEqual(open_button.form_id, "open-form")
        self.assertEqual(open_button.attrs["type"], "submit")
        self.assertEqual(download_button.attrs["type"], "button")
        self.assertIsNone(download_button.form_id)
        self.assertFalse([button.text for button in buttons if not button.attrs.get("type")])

    def test_index_html_keeps_conservative_status_tokens(self) -> None:
        html = index_html("task-token", language="en")

        required_markers = (
            "case identifier",
            "evidence source authorization",
            "local-first",
            "candidate-unvalidated",
            "authorization required",
            "verification required",
            "analysis pending",
            "hash/check pending",
            "custody/audit notes pending",
            "detector output requires review",
            "export draft",
            "report not court-ready until reviewed",
        )
        for marker in required_markers:
            self.assertIn(marker, html)

    def test_index_html_first_viewport_exposes_deepfake_decision_evidence_path(self) -> None:
        html = index_html("task-token", language="en")
        first_viewport = html.split('<nav class="tabs"', 1)[0]

        required_markers = (
            "Deepfake candidate review",
            "Question: is this media a deepfake candidate?",
            "Operator decision still required",
            "why flagged",
            "Evidence source",
            "Media / video candidates",
            "Analysis status",
            "Verification status",
            "Export",
            "Report",
            "local-first",
            "candidate-unvalidated",
            "verification required",
            "analysis pending",
            "hash/check pending",
            "custody/audit notes pending",
            "detector output requires review",
            "export draft",
            "report not court-ready until reviewed",
        )
        for marker in required_markers:
            self.assertIn(marker, first_viewport)
        for forbidden_marker in (
            "deepfake proven",
            "fake confirmed",
            "authentic confirmed",
            "court-certified",
            "production-ready",
            "legally admissible",
            ):
            self.assertNotIn(forbidden_marker, first_viewport.lower())

    def test_index_html_places_operator_question_flow_before_detail_panels(self) -> None:
        html = index_html("task-token", language="en")
        first_viewport = html.split('<div class="workbench-grid">', 1)[0]

        required_markers = (
            'class="operator-question-strip"',
            "Evidence source",
            "Media / video candidates",
            "Candidate / suspicion signals",
            "Analysis status",
            "Verification status",
            "Export draft",
            "Report review state",
            "Scan / review evidence",
        )
        for marker in required_markers:
            self.assertIn(marker, first_viewport)

        ordered_markers = (
            "Evidence source",
            "Media / video candidates",
            "Candidate / suspicion signals",
            "Analysis status",
            "Verification status",
            "Export draft",
            "Report review state",
        )
        marker_offsets = [first_viewport.index(marker) for marker in ordered_markers]
        self.assertEqual(marker_offsets, sorted(marker_offsets))

    def test_table_reason_does_not_fallback_to_raw_verdict_text(self) -> None:
        app_js = (Path(__file__).resolve().parents[1] / "webapp_index_app.js").read_text(encoding="utf-8")
        match = re.search(r"function strongestReason\(result\) \{(?P<body>.*?)\n    \}", app_js, flags=re.DOTALL)

        self.assertIsNotNone(match)
        body = match.group("body") if match else ""
        self.assertNotIn("result.verdict", body)
        self.assertIn("translate('table.noSignal')", body)

    def test_index_html_i18n_mappings_cover_template_keys(self) -> None:
        template = (Path(__file__).resolve().parents[1] / "webapp_index.html").read_text(encoding="utf-8")
        rendered_runtime = index_html("task-token", language="en").split("<script>", 1)[1]
        text_keys = set(re.findall(r'data-i18n="([^"]+)"', template))
        aria_keys = set(re.findall(r'data-i18n-aria-label="([^"]+)"', template))
        status_tokens = set(re.findall(r'data-status-token="([^"]+)"', template))

        for language in ("en", "ko"):
            self.assertFalse((text_keys | aria_keys) - set(MESSAGES[language]))
        self.assertFalse(status_tokens - set(STATUS_LABELS["ko"]))
        for key in text_keys | aria_keys:
            self.assertGreaterEqual(rendered_runtime.count(f'"{key}":'), 2)
        for token in status_tokens:
            self.assertIn(token, rendered_runtime)

    def test_index_html_initial_korean_copy_matches_runtime_claim_tokens(self) -> None:
        initial_korean_dom = index_html("task-token", language="ko").split("<script>", 1)[0]
        rendered_runtime = index_html("task-token", language="ko").split("<script>", 1)[1]

        for key in ("decision.copy", "decision.reasonEmpty", "source.copy", "field.maxBytes", "field.temporalJson", "table.heatmap", "table.why"):
            self.assertIn(MESSAGES["ko"][key], initial_korean_dom)
            self.assertIn(MESSAGES["ko"][key], rendered_runtime)
        for token in ("authorization required", "custody/audit notes pending", "report not court-ready until reviewed"):
            expected = f'{token} / {STATUS_LABELS["ko"][token]}'
            self.assertIn(expected, initial_korean_dom)
        for key in ("language.aria", "session.aria", "workbench.aria", "claimBoundaries.aria", "decision.aria", "caseLedger.aria"):
            self.assertIn(f'aria-label="{MESSAGES["ko"][key]}"', initial_korean_dom)
            self.assertNotIn(f'aria-label="{MESSAGES["en"][key]}"', initial_korean_dom)
        self.assertIn("candidate signal", initial_korean_dom)
        self.assertIn("sample-only", initial_korean_dom)
        self.assertNotIn("머눕니다", initial_korean_dom)
        self.assertNotIn("머눕니다", rendered_runtime)
