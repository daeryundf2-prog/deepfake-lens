from __future__ import annotations

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

from deepfake_lens.webapp_index import index_html


class _CjkContractParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[dict[str, str]] = []
        self.separator_parents: list[str] = []
        self.bilingual_status_ids: set[str] = set()

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        del tag
        attributes = {key: value or "" for key, value in attrs}
        classes = set(attributes.get("class", "").split())
        if "phrase-separator" in classes:
            parent_classes = self.stack[-1].get("class", "") if self.stack else ""
            self.separator_parents.append(parent_classes)
        if "data-bilingual-status" in attributes and attributes.get("id"):
            self.bilingual_status_ids.add(attributes["id"])
        self.stack.append(attributes)

    def handle_endtag(self, tag: str) -> None:
        del tag
        self.stack.pop()


class WebappCjkLayoutContractTests(unittest.TestCase):
    def test_korean_high_salience_phrases_use_semantic_phrase_spans(self) -> None:
        html = index_html("task-token", language="ko")

        self.assertIn('data-i18n-phrase="candidates.strongestSignal"', html)
        self.assertIn('class="phrase-en"', html)
        parser = _CjkContractParser()
        parser.feed(html)

        self.assertTrue(parser.separator_parents)
        self.assertTrue(
            all("phrase-en" in parent.split() for parent in parser.separator_parents)
        )
        self.assertIn('class="phrase-ko" lang="ko"', html)

    def test_dynamic_panel_statuses_use_semantic_bilingual_renderer(self) -> None:
        html = index_html("task-token", language="ko")
        parser = _CjkContractParser()
        parser.feed(html)

        self.assertEqual(
            {
                "analysis-state",
                "candidate-state",
                "decision-state",
                "export-state",
                "report-state",
                "verification-state",
            },
            parser.bilingual_status_ids,
        )

    def test_dynamic_status_phrases_use_safe_dom_rendering(self) -> None:
        html = index_html("task-token", language="ko")
        status_script = html.split("function renderWorkbenchState", 1)[0]

        self.assertIn("renderStatusPhrase(target, token, prefix)", html)
        self.assertIn("document.createTextNode", status_script)
        self.assertIn("target.replaceChildren", status_script)
        self.assertNotIn("target.innerHTML", status_script)

    def test_nowrap_is_scoped_to_short_high_salience_korean_phrases(self) -> None:
        html = index_html("task-token", language="ko")
        css = html.split("<style>", 1)[1].split("</style>", 1)[0]
        protected_phrase_rule = re.compile(
            r"\.bilingual-phrase\.protect-ko-phrase\s+\.phrase-ko\s*\{"
            r"(?=[^}]*white-space:\s*nowrap)",
            re.DOTALL,
        )

        self.assertEqual(3, html.count("data-protect-ko-phrase"))
        self.assertRegex(css, protected_phrase_rule)
        self.assertNotRegex(
            css,
            re.compile(
                r"\.bilingual-phrase\s+\.phrase-(?:en|ko)\s*\{"
                r"(?=[^}]*white-space:\s*nowrap)",
                re.DOTALL,
            ),
        )

    def test_long_status_phrases_wrap_without_clipping_or_truncation(self) -> None:
        html = index_html("task-token", language="ko")
        css = html.split("<style>", 1)[1].split("</style>", 1)[0]

        for status_id in ("verification-state", "export-state", "report-state"):
            status_tag = re.search(rf'<span\b[^>]*id="{status_id}"[^>]*>', html)
            self.assertIsNotNone(status_tag)
            assert status_tag is not None
            self.assertNotIn("data-protect-ko-phrase", status_tag.group(0))

        self.assertRegex(
            css,
            re.compile(
                r"\.bilingual-phrase\s*\{"
                r"(?=[^}]*min-width:\s*0)"
                r"(?=[^}]*max-width:\s*100%)",
                re.DOTALL,
            ),
        )
        self.assertNotIn("overflow: hidden", css)
        self.assertNotIn("text-overflow:", css)

    def test_bilingual_separator_is_hidden_globally_without_media_dependency(self) -> None:
        html = index_html("task-token", language="ko")
        css = (
            Path(__file__).parents[1] / "webapp_index_style_remediation.css"
        ).read_text(encoding="utf-8")
        global_css = css.split("@media", 1)[0]
        separator_rule = re.compile(
            r"\.bilingual-phrase\s+\.phrase-separator\s*\{"
            r"(?=[^}]*display:\s*none)",
            re.DOTALL,
        )
        bilingual_rule = re.compile(
            r"\.bilingual-phrase\s*\{"
            r"(?=[^}]*column-gap:\s*var\(--space-1\))"
            r"(?=[^}]*flex-wrap:\s*wrap)",
            re.DOTALL,
        )

        self.assertIn(
            '<strong class="bilingual-phrase protect-ko-phrase" '
            'data-i18n-phrase="candidates.strongestSignal"',
            html,
        )
        self.assertIn(
            'aria-label="Strongest candidate signal / 가장 강한 후보 신호"', html
        )
        self.assertRegex(global_css, separator_rule)
        self.assertRegex(global_css, bilingual_rule)

    def test_language_options_meet_touch_target_minimum(self) -> None:
        html = index_html("task-token", language="ko")
        css = html.split("<style>", 1)[1].split("</style>", 1)[0]
        language_rule = re.compile(
            r"\.language-option\s*\{(?=[^}]*min-height:\s*44px)",
            re.DOTALL,
        )

        self.assertRegex(css, language_rule)
        self.assertEqual(2, html.count('class="language-option"'))


if __name__ == "__main__":
    unittest.main()
