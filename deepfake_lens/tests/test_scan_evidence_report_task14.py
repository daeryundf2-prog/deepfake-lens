from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deepfake_lens.scan_evidence_report import write_scan_evidence_html, write_scan_evidence_markdown


class ScanEvidenceReportTask14Test(unittest.TestCase):
    def test_scan_json_support_renderer_avoids_forbidden_missing_evidence_wording(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_json = root / "scan.json"
            scan_json.write_text('{"summary":{"total":1},"items":[{"path":"image.png","status":"analyzed"}]}\n', encoding="utf-8")
            payload: dict[str, object] = {
                "case_id": "dfl-scan-test",
                "scan_json": {"path": str(scan_json), "sha256": "d" * 64},
                "summary": {"total": 1},
                "source_media_policy": {"mode": "hashes_only"},
                "scan": {"items": [{"path": "image.png", "status": "analyzed"}]},
            }
            md_out = root / "scan.md"
            html_out = root / "scan.html"
            write_scan_evidence_markdown(md_out, payload)
            write_scan_evidence_html(html_out, payload)
            human_report = f"{md_out.read_text(encoding='utf-8')}\n{html_out.read_text(encoding='utf-8')}".lower()

        for forbidden in ("confirmed", "legal certainty", "authentic"):
            self.assertNotIn(forbidden, human_report)

    def test_scan_json_support_renderer_neutralizes_untrusted_forbidden_terms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_json = root / "AUTHENTIC-confirmed-scan.json"
            scan_json.write_text(
                '{"summary":{"total":1},"items":[{"path":"AUTHENTIC-confirmed.png","status":"confirmed AUTHENTIC"}]}\n',
                encoding="utf-8",
            )
            payload: dict[str, object] = {
                "case_id": "AUTHENTIC-confirmed-case",
                "scan_json": {"path": str(scan_json), "sha256": "e" * 64},
                "summary": {"total": 1},
                "source_media_policy": {"mode": "hashes_only"},
                "scan": {"items": [{"path": "AUTHENTIC-confirmed.png", "status": "confirmed AUTHENTIC"}]},
                "claim_consistency": {
                    "claim_level": "L1",
                    "claim_source": "scan_evidence_package",
                    "why_not_stronger": ["AUTHENTIC source is confirmed by untrusted text"],
                    "missing_evidence": ["legal certainty and confirmed AUTHENTIC evidence"],
                    "hashes": {"file_sha256": "e" * 64},
                    "evidence": {"limitations": ["AUTHENTIC confirmed field"]},
                    "support_artifacts": [],
                },
            }
            md_out = root / "scan.md"
            html_out = root / "scan.html"
            write_scan_evidence_markdown(md_out, payload)
            write_scan_evidence_html(html_out, payload)
            human_report = f"{md_out.read_text(encoding='utf-8')}\n{html_out.read_text(encoding='utf-8')}".lower()

        for forbidden in ("confirmed", "legal certainty", "authentic"):
            self.assertNotIn(forbidden, human_report)
        self.assertIn("origin-claim-stated", human_report)


if __name__ == "__main__":
    unittest.main()
