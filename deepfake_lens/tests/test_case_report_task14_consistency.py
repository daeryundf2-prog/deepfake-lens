from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deepfake_lens.case_report import build_case_report, write_case_report_html, write_case_report_markdown
from deepfake_lens.claims import has_affirmative_certainty_language
from deepfake_lens.tests.case_report_task14_helpers import mapping, png_fixture, rows, strings


class CaseReportTask14ConsistencyTest(unittest.TestCase):
    def test_w10_claim_consistency_is_identical_in_json_markdown_and_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(png_fixture())
            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)
            md_out = root / "report.md"
            html_out = root / "report.html"
            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)
            markdown = md_out.read_text(encoding="utf-8")
            html = html_out.read_text(encoding="utf-8")

        consistency = mapping(payload["claim_consistency"])
        hashes = mapping(consistency["hashes"])
        evidence = mapping(consistency["evidence"])
        why_not = strings(consistency["why_not_stronger"])
        self.assertEqual(consistency["claim_level"], mapping(payload["claim_boundary"])["claim_strength_level"])
        self.assertEqual(hashes["file_sha256"], mapping(payload["target"])["sha256"])
        self.assertTrue(hashes["normalized_analysis_hash"])
        self.assertTrue(mapping(evidence["metadata"]))
        self.assertTrue(mapping(evidence["timeline"]))
        self.assertTrue(mapping(evidence["model_outputs"]))
        self.assertTrue(mapping(evidence["thresholds"]))
        self.assertTrue(mapping(evidence["confidence_intervals"]))
        self.assertTrue(mapping(evidence["provenance_watermark_result"]))
        self.assertIn(f"Claim level: `{consistency['claim_level']}`", markdown)
        self.assertIn(f"Why not stronger: {'; '.join(why_not[:6])}", markdown)
        self.assertIn(str(consistency["claim_level"]), html)
        self.assertIn(why_not[0], html)

    def test_w10_weak_sample_only_and_no_provenance_cases_list_missing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(png_fixture())
            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)

        consistency = mapping(payload["claim_consistency"])
        missing = strings(consistency["missing_evidence"])
        why_not = " ".join(strings(consistency["why_not_stronger"])).lower()
        self.assertIn("provenance", " ".join(missing).lower())
        self.assertIn("sample", " ".join(missing).lower())
        self.assertIn("held-out", why_not)
        self.assertNotIn(str(consistency["claim_level"]), {"L4", "L5"})

    def test_w10_support_and_calibration_artifacts_are_not_final_verdicts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(png_fixture())
            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)

        support_rows = rows(mapping(payload["claim_consistency"])["support_artifacts"])
        support_names = {str(row["name"]) for row in support_rows}
        self.assertTrue({"scan", "mixed", "fusion_profile", "threshold_profile"}.issubset(support_names))
        self.assertTrue(all(row["final_verdict"] is False for row in support_rows))
        self.assertTrue(all(str(row["role"]) in {"support", "calibration"} for row in support_rows))

    def test_w10_strong_claim_fixture_requires_benchmark_threshold_and_provenance_gate(self) -> None:
        payload: dict[str, object] = {
            "target": {"sha256": "a" * 64},
            "verdict": {"label": "likely_ai_or_manipulated", "confidence": "high", "threshold": 90},
            "claim_strength": {"level": "L4", "label_ko": "gate-backed lane triage", "blockers": []},
            "claim_boundary": {"claim_strength_level": "L4", "why_not_stronger": [], "unsupported_lanes": [], "sample_only_lanes": []},
            "file_evidence": [
                {
                    "sha256": "a" * 64,
                    "normalized_hash": "b" * 64,
                    "extraction_log": {"source": "synthetic_test_fixture"},
                    "metadata_provenance_state": {"provenance_status": "verified", "state": "provenance_verified"},
                    "model_lane_scores": {"scan_score": 98},
                    "thresholds": {"case_threshold": 90, "threshold_source": "heldout_benchmark"},
                    "confidence_interval": {"status": "attached", "lower": 0.91, "upper": 0.97},
                    "limitations": ["Synthetic wording fixture only; not detector evidence."],
                }
            ],
            "limitations": ["Synthetic wording fixture only; not detector evidence."],
            "evidence_cards": [{"strength": "verified", "supports": "source_hint", "detail": "verified provenance fixture"}],
        }
        from deepfake_lens.report_consistency_w10 import build_claim_consistency

        consistency = build_claim_consistency(payload)
        gates = strings(consistency["strong_claim_gates"])
        self.assertEqual(consistency["claim_level"], "L4")
        self.assertTrue(any("benchmark" in gate.lower() for gate in gates))
        self.assertTrue(any("threshold" in gate.lower() for gate in gates))
        self.assertTrue(any("provenance" in gate.lower() for gate in gates))

    def test_case_report_explains_evidence_basis_and_limitations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(png_fixture())
            (case_root / "voice.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)
            md_out = root / "report.md"
            html_out = root / "report.html"
            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)
            markdown = md_out.read_text(encoding="utf-8")
            html = html_out.read_text(encoding="utf-8")

        explanation = mapping(payload["evidence_basis_summary"])
        basis = mapping(explanation["basis"])
        self.assertEqual(explanation["version"], "deepfake-lens-evidence-basis-summary-v1")
        self.assertEqual(mapping(basis["threshold_and_calibration"])["threshold_source"], "case_report_parameter")
        self.assertEqual(mapping(basis["source_hint"])["claim_type"], "hint_only")
        self.assertIn("audio_items", mapping(basis["video_audio_sample_coverage"]))
        self.assertTrue(strings(explanation["what_this_does_not_prove"]))
        self.assertIn("## Evidence Basis", markdown)
        self.assertIn("## Threshold and calibration", markdown)
        self.assertIn("## Provenance", markdown)
        self.assertIn("## What this does not prove", markdown)
        self.assertIn("Evidence Basis", html)
        self.assertIn("Threshold and calibration", html)
        human_report = f"{markdown}\n{html}".lower()
        for forbidden in ("confirmed", "legal certainty", "authentic"):
            self.assertNotIn(forbidden, human_report)
        self.assertFalse(has_affirmative_certainty_language(markdown))
        self.assertFalse(has_affirmative_certainty_language(html))


if __name__ == "__main__":
    unittest.main()
