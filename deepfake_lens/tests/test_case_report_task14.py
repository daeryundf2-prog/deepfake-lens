from __future__ import annotations

import tempfile
import unittest
import subprocess
import sys
from pathlib import Path

from deepfake_lens.case_report import build_case_report, write_case_report_html, write_case_report_markdown
from deepfake_lens.claims import has_affirmative_certainty_language
from deepfake_lens.tests.case_report_task14_helpers import mapping as _mapping, png_fixture as _png, rows as _rows, strings as _strings


class CaseReportTask14Test(unittest.TestCase):
    def test_mixed_media_report_has_stable_schema_file_evidence_and_package_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())
            (case_root / "clip.mp4").write_bytes(b"not a real mp4 fixture")
            (case_root / "voice.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
            (case_root / "notes.txt").write_text("unsupported local note", encoding="utf-8")

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)

            schema = _mapping(payload["schema"])
            taxonomy = _strings(schema["supported_evidence_classes"])
            file_rows = _rows(payload["file_evidence"])
            package = _mapping(payload["evidence_package_manifest"])
            package_artifacts = _rows(package["artifacts"])
            names = {Path(str(row["path"])).name for row in file_rows}
            unsupported = next(row for row in file_rows if Path(str(row["path"])).name == "notes.txt")

            self.assertEqual(schema["version"], "case-report-schema-v2")
            self.assertTrue({"ai_generated", "manipulated", "edited_or_transcoded", "metadata_anomaly", "verified_watermark_or_provenance", "unsupported", "review_needed"}.issubset(set(taxonomy)))
            self.assertEqual(names, {"image.png", "clip.mp4", "voice.wav", "notes.txt"})
            self.assertTrue(all(row["sha256"] for row in file_rows))
            self.assertTrue(all(row["claim_level"] for row in file_rows))
            self.assertTrue(all(_mapping(row["threshold_basis"])["threshold"] == 50 for row in file_rows))
            self.assertTrue(all(row["reproduce_command"] for row in file_rows))
            self.assertIn("unsupported", _strings(unsupported["evidence_classes"]))
            self.assertEqual(_mapping(package["source_media_policy"])["mode"], "hashes_only")
            self.assertTrue(package_artifacts)
            self.assertTrue(all(row["sha256"] for row in package_artifacts))

    def test_evidence_package_manifest_excludes_source_media_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            source = case_root / "image.png"
            source.write_bytes(_png())

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50)

            package = _mapping(payload["evidence_package_manifest"])
            excluded = _rows(package["excluded_source_media"])
            artifact_paths = {str(row["path"]) for row in _rows(package["artifacts"])}

            self.assertEqual(_mapping(package["source_media_policy"])["include_original_media"], False)
            self.assertTrue(any(row["path"] == str(source) and row["sha256"] for row in excluded))
            self.assertFalse(any(path.endswith("original-media/image.png") for path in artifact_paths))

    def test_case_report_does_not_copy_original_media_without_explicit_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            source = case_root / "private-image.png"
            source.write_bytes(_png())
            artifact_root = root / "artifacts"

            payload = build_case_report(case_root, artifact_root=artifact_root, pixel_mode="off", threshold=50, extract_videos=False)

        policy = _mapping(payload["source_media_policy"])
        package = _mapping(payload["evidence_package_manifest"])
        package_policy = _mapping(package["source_media_policy"])
        copied_originals = _rows(policy["copied_originals"])
        included_source_media = _rows(package["included_source_media"])

        self.assertEqual(policy["mode"], "hashes_only")
        self.assertEqual(package_policy["mode"], "hashes_only")
        self.assertEqual(copied_originals, [])
        self.assertEqual(included_source_media, [])
        self.assertFalse((artifact_root / "original-media" / source.name).exists())

    def test_human_reports_include_reproduce_command_and_evidence_basis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50)
            md_out = root / "report.md"
            html_out = root / "report.html"

            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)

            markdown = md_out.read_text(encoding="utf-8")
            html = html_out.read_text(encoding="utf-8")

            self.assertIn("## Reproduce", markdown)
            self.assertIn("python -m deepfake_lens report", markdown)
            self.assertIn("## Evidence Basis", markdown)
            self.assertIn("threshold_source", markdown)
            self.assertIn("Reproduce", html)
            self.assertIn("python -m deepfake_lens report", html)
            self.assertIn("Evidence Basis", html)
            self.assertIn("threshold_source", html)

    def test_reports_expose_claim_honesty_lanes_wording_and_manual_review_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())
            (case_root / "clip.mp4").write_bytes(b"not a real mp4 fixture")
            (case_root / "voice.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
            (case_root / "notes.txt").write_text("unsupported local note", encoding="utf-8")

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)
            md_out = root / "report.md"
            html_out = root / "report.html"
            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)

            markdown = md_out.read_text(encoding="utf-8")
            html = html_out.read_text(encoding="utf-8")

        honesty = _mapping(payload["claim_honesty"])
        lane_status = {str(row["lane"]): str(row["status"]) for row in _rows(honesty["detector_lanes"])}
        wording_blocks = _mapping(honesty["wording_blocks"])
        self.assertEqual(lane_status["pixel_model"], "available")
        self.assertEqual(lane_status["video"], "available")
        self.assertEqual(lane_status["audio"], "available")
        self.assertIn("source_attribution", _strings(honesty["unsupported_lanes"]))
        self.assertIn("provenance", _strings(honesty["unsupported_lanes"]))
        self.assertTrue(_strings(honesty["why_not_stronger"]))
        self.assertTrue(_strings(wording_blocks["allowed"]))
        self.assertTrue(_strings(wording_blocks["forbidden"]))
        self.assertIn("False positive note", markdown)
        self.assertIn("False negative note", markdown)
        self.assertIn("Manual review", markdown)
        self.assertIn("Detector lanes", markdown)
        self.assertIn("Unsupported lanes", html)
        self.assertFalse(has_affirmative_certainty_language(markdown))
        self.assertFalse(has_affirmative_certainty_language(html))

    def test_report_cli_writes_requested_evidence_dir_without_original_media(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            evidence_dir = root / "evidence-package"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "report",
                    str(case_root),
                    "--out",
                    str(root / "report.json"),
                    "--md-out",
                    str(root / "report.md"),
                    "--evidence-dir",
                    str(evidence_dir),
                    "--pixel",
                    "off",
                    "--threshold",
                    "50",
                    "--no-extract-videos",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue((evidence_dir / "scan.json").exists())
            self.assertTrue((evidence_dir / "repro.json").exists())
            self.assertFalse((evidence_dir / "original-media").exists())

    def test_report_cli_scan_json_writes_human_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence_dir = root / "evidence-package"
            scan_json = root / "scan.json"
            scan_json.write_text(
                '{"summary":{"total":1},"items":[{"path":"image.png","status":"analyzed"}]}\n',
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "report",
                    "--scan-json",
                    str(scan_json),
                    "--out",
                    str(root / "report.json"),
                    "--md-out",
                    str(root / "report.md"),
                    "--html-out",
                    str(root / "report.html"),
                    "--evidence-dir",
                    str(evidence_dir),
                    "--redact-paths",
                    "--no-extract-videos",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            markdown = (root / "report.md").read_text(encoding="utf-8")
            html = (root / "report.html").read_text(encoding="utf-8")
            self.assertIn("Evidence Basis", markdown)
            self.assertIn("Threshold and calibration", markdown)
            self.assertIn("Provenance", markdown)
            self.assertIn("What this does not prove", markdown)
            self.assertIn("Reproduce", markdown)
            self.assertIn("sha256", markdown)
            self.assertIn("Evidence Basis", html)
            self.assertIn("Threshold and calibration", html)
            self.assertIn("Provenance", html)
            self.assertIn("What this does not prove", html)
            self.assertIn("Reproduce", html)
            human_report = f"{markdown}\n{html}".lower()
            for forbidden in ("confirmed", "legal certainty", "authentic"):
                self.assertNotIn(forbidden, human_report)
            self.assertTrue((evidence_dir / "case-report.json").exists())
            self.assertFalse((evidence_dir / "original-media").exists())

if __name__ == "__main__":
    unittest.main()
