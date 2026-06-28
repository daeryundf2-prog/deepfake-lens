from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deepfake_lens.case_report import build_case_report, write_case_report_html, write_case_report_markdown
from deepfake_lens.tests.case_report_task14_helpers import png_fixture


class CaseReportTask14RedactionTest(unittest.TestCase):
    def test_redacted_human_report_does_not_expose_absolute_source_or_artifact_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "sensitive-case"
            case_root.mkdir()
            source = case_root / "private-image.png"
            source.write_bytes(png_fixture())
            artifact_root = root / "artifacts"
            payload = build_case_report(
                case_root,
                artifact_root=artifact_root,
                pixel_mode="off",
                threshold=50,
                extract_videos=False,
                redact_paths=True,
            )
            md_out = root / "redacted.md"
            write_case_report_markdown(md_out, payload)
            markdown = md_out.read_text(encoding="utf-8")

        self.assertIn(source.name, markdown)
        self.assertNotIn(str(source), markdown)
        self.assertNotIn(str(case_root), markdown)
        self.assertNotIn(str(artifact_root), markdown)

    def test_strict_redacted_human_report_does_not_expose_source_basenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "sensitive-case"
            case_root.mkdir()
            source = case_root / "private-image.png"
            source.write_bytes(png_fixture())
            artifact_root = root / "artifacts"
            payload = build_case_report(
                case_root,
                artifact_root=artifact_root,
                pixel_mode="off",
                threshold=50,
                extract_videos=False,
                redact_paths=True,
                strict_redaction=True,
            )
            md_out = root / "redacted.md"
            html_out = root / "redacted.html"
            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)
            human_report = md_out.read_text(encoding="utf-8") + "\n" + html_out.read_text(encoding="utf-8")

        self.assertEqual(payload["redaction_policy"], "strict_path_and_basename")
        self.assertNotIn(source.name, human_report)
        self.assertNotIn(str(source), human_report)
        self.assertNotIn(str(case_root), human_report)
        self.assertNotIn(str(artifact_root), human_report)
        self.assertIn("[redacted-basename]", human_report)


if __name__ == "__main__":
    unittest.main()
