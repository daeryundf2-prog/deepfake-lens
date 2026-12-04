from __future__ import annotations

import importlib
import re
import unittest
from pathlib import Path

from deepfake_lens.claim_status_contract import FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES
from deepfake_lens.tests.webapp_task5_html_helpers import button_by_attribute
from deepfake_lens.tests.webapp_task5_html_helpers import button_by_text
from deepfake_lens.tests.webapp_task5_html_helpers import buttons
from deepfake_lens.webapp import _index_language
from deepfake_lens.webapp_i18n import MESSAGES, STATUS_LABELS
from deepfake_lens.webapp_index import index_html


class WebappTask5Tests(unittest.TestCase):
    def test_package_boundary_keeps_legacy_web_imports(self) -> None:
        module_pairs = (
            ("deepfake_lens.webapp_scan_payloads", "deepfake_lens.scan.web_payloads", "_scan_payload"),
            ("deepfake_lens.web_security", "deepfake_lens.web.security", "path_violation"),
            ("deepfake_lens.webapp_reports", "deepfake_lens.reporting.web_payloads", "_result_payload"),
            ("deepfake_lens.webapp_errors", "deepfake_lens.web.errors", "web_error"),
            ("deepfake_lens.claim_status_contract", "deepfake_lens.claim_policy.status_contract", "STATUS_TOKENS"),
        )

        for legacy_name, package_name, symbol_name in module_pairs:
            legacy_module = importlib.import_module(legacy_name)
            package_module = importlib.import_module(package_name)

            self.assertIs(
                getattr(legacy_module, symbol_name),
                getattr(package_module, symbol_name),
            )

    def test_index_html_uses_no_build_inline_style_and_script_pipeline(self) -> None:
        html = index_html("task-token", language="en")

        self.assertIn('<meta name="deepfake-lens-token" content="task-token">', html)
        self.assertIn("<style>", html)
        self.assertIn(":root {", html)
        self.assertIn("--surface-base", html)
        self.assertIn("<script>", html)
        self.assertIn("function initializeLanguage()", html)
        self.assertIn(
            "document.querySelector('#scan-form').addEventListener('submit'", html
        )
        self.assertNotIn("__DEEPFAKE_LENS_", html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertNotIn('href="webapp_index', html)

    def test_compare_control_uses_csrf_protected_post(self) -> None:
        html = index_html("task-token", language="en")

        self.assertIn("postJson('/api/compare', formPayload", html)
        self.assertNotIn("fetchJson('/api/compare?", html)

    def test_index_html_renders_default_english_and_korean_query_state(self) -> None:
        english_html = index_html("task-token", language=_index_language(""))
        korean_html = index_html("task-token", language=_index_language("lang=ko"))

        self.assertEqual(_index_language("lang=KO"), "ko")
        self.assertEqual(_index_language("lang=fr"), "en")
        self.assertIn(
            '<html lang="en" data-default-language="en" data-active-language="en">',
            english_html,
        )
        self.assertIn('data-lang-option="en" aria-pressed="true"', english_html)
        self.assertIn('data-lang-option="ko" aria-pressed="false"', english_html)
        self.assertIn(
            "Review evidence to decide whether media is a deepfake candidate, not a confirmed verdict.",
            english_html,
        )

        initial_korean_dom = korean_html.split("<script>", 1)[0]
        self.assertIn(
            '<html lang="ko" data-default-language="en" data-active-language="ko">',
            initial_korean_dom,
        )
        self.assertIn('data-lang-option="en" aria-pressed="false"', initial_korean_dom)
        self.assertIn('data-lang-option="ko" aria-pressed="true"', initial_korean_dom)
        self.assertIn("딥페이크 후보 검토 근거", initial_korean_dom)
        self.assertIn(
            "전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다", initial_korean_dom
        )
        self.assertNotIn(
            "Review evidence to decide whether media is a deepfake candidate, not a confirmed verdict.",
            initial_korean_dom,
        )

    def test_index_html_preserves_button_type_and_submit_semantics(self) -> None:
        parsed_buttons = buttons(index_html("task-token", language="en"))

        english_toggle = button_by_attribute(parsed_buttons, "data-lang-option", "en")
        korean_toggle = button_by_attribute(parsed_buttons, "data-lang-option", "ko")
        scan_button = button_by_text(parsed_buttons, "Run local scan")
        open_button = button_by_text(parsed_buttons, "Open Result")
        download_button = button_by_text(parsed_buttons, "Download Result")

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
        self.assertFalse(
            [button.text for button in parsed_buttons if not button.attrs.get("type")]
        )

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

    def test_index_html_first_viewport_exposes_deepfake_decision_evidence_path(
        self,
    ) -> None:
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
        for forbidden_marker in FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES:
            self.assertNotIn(forbidden_marker, first_viewport.lower())

    def test_index_html_places_operator_question_flow_before_detail_panels(
        self,
    ) -> None:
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
        app_js = (
            Path(__file__).resolve().parents[1] / "webapp_index_app_i18n.js"
        ).read_text(encoding="utf-8")
        match = re.search(
            r"function strongestReason\(result\) \{(?P<body>.*?)\n    \}",
            app_js,
            flags=re.DOTALL,
        )

        self.assertIsNotNone(match)
        body = match.group("body") if match else ""
        self.assertNotIn("result.verdict", body)
        self.assertIn("translate('table.noSignal')", body)

    def test_index_html_i18n_mappings_cover_template_keys(self) -> None:
        template = (
            Path(__file__).resolve().parents[1] / "webapp_index.html"
        ).read_text(encoding="utf-8")
        rendered_runtime = index_html("task-token", language="en").split("<script>", 1)[
            1
        ]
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
        initial_korean_dom = index_html("task-token", language="ko").split(
            "<script>", 1
        )[0]
        rendered_runtime = index_html("task-token", language="ko").split("<script>", 1)[
            1
        ]

        for key in (
            "decision.copy",
            "decision.reasonEmpty",
            "source.copy",
            "field.maxBytes",
            "field.temporalJson",
            "table.heatmap",
            "table.why",
        ):
            self.assertIn(MESSAGES["ko"][key], initial_korean_dom)
            self.assertIn(MESSAGES["ko"][key], rendered_runtime)
        for token in (
            "authorization required",
            "custody/audit notes pending",
            "report not court-ready until reviewed",
        ):
            expected = f"{token} / {STATUS_LABELS['ko'][token]}"
            self.assertIn(expected, initial_korean_dom)
        for key in (
            "language.aria",
            "session.aria",
            "workbench.aria",
            "claimBoundaries.aria",
            "decision.aria",
            "caseLedger.aria",
        ):
            self.assertIn(f'aria-label="{MESSAGES["ko"][key]}"', initial_korean_dom)
            self.assertNotIn(f'aria-label="{MESSAGES["en"][key]}"', initial_korean_dom)
        self.assertIn("candidate signal", initial_korean_dom)
        self.assertIn("sample-only", initial_korean_dom)
        self.assertNotIn("머눕니다", initial_korean_dom)
        self.assertNotIn("머눕니다", rendered_runtime)
