from __future__ import annotations

import tempfile
import unittest
import zlib
from pathlib import Path

from deepfake_lens.case_report import build_case_report, write_case_report_html, write_case_report_markdown
from deepfake_lens.case_report_explanation import attach_case_explanation
from deepfake_lens.case_report_explanation_render import case_explanation_markdown_lines
from deepfake_lens.claims import has_affirmative_certainty_language


REQUIRED_REASON_CODES = {
    "pixel_model_anomaly",
    "face_manipulation",
    "video_temporal_anomaly",
    "audio_spoof_signal",
    "metadata_timeline_conflict",
    "provenance_verified",
    "provenance_missing",
    "source_abstained",
}


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + kind + data + checksum.to_bytes(4, "big")


def _png() -> bytes:
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    raw = b"\x00\xff\xff\xff"
    idat = _chunk(b"IDAT", zlib.compress(raw))
    return header + ihdr + idat + _chunk(b"IEND", b"")


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected row list, got {type(value).__name__}")
    return [_mapping(item) for item in value]


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"expected string list, got {type(value).__name__}")
    return [str(item) for item in value]


class CaseReportWave12Test(unittest.TestCase):
    def test_case_report_explains_hashes_reason_codes_claim_ladder_and_uncertainty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())
            (case_root / "clip.mp4").write_bytes(b"not a real mp4 fixture")
            (case_root / "voice.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
            (case_root / "notes.txt").write_text("unsupported local note", encoding="utf-8")

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)

        explanation = _mapping(payload["case_explanation"])
        claim_boundary = _mapping(payload["claim_boundary"])
        taxonomy = {str(row["code"]) for row in _rows(explanation["reason_code_taxonomy"])}
        claim_ladder = _mapping(explanation["claim_strength_ladder"])
        lane_uncertainty = _rows(explanation["lane_uncertainty"])
        file_rows = _rows(payload["file_evidence"])

        self.assertEqual(explanation["version"], "deepfake-lens-case-explanation-v1")
        self.assertTrue(REQUIRED_REASON_CODES.issubset(taxonomy))
        self.assertEqual(set(claim_ladder), {"L0", "L1", "L2", "L3", "L4", "L5"})
        self.assertTrue(_strings(explanation["why_suspicious"]))
        self.assertTrue(_strings(explanation["why_not_stronger"]))
        self.assertEqual(claim_boundary["source"], "case_explanation")
        self.assertTrue(_rows(claim_boundary["lane_uncertainty"]))
        self.assertTrue(_strings(claim_boundary["sample_only_lanes"]))
        for row in file_rows:
            self.assertTrue(row["sha256"])
            self.assertTrue(row["normalized_hash"])
            self.assertTrue(_mapping(row["extraction_log"]))
            self.assertTrue(_mapping(row["metadata_provenance_state"]))
            self.assertTrue(_mapping(row["model_lane_scores"]))
            self.assertTrue(_mapping(row["thresholds"]))
            self.assertTrue(row["calibration_version"])
            self.assertTrue(_mapping(row["confidence_interval"]))
            self.assertIn("status", _mapping(row["source_hints"]))
            self.assertTrue(_strings(row["reason_codes"]))
            self.assertTrue(_strings(row["limitations"]))
        self.assertTrue(any(row["sample_only"] for row in lane_uncertainty))

    def test_human_reports_and_web_payload_share_the_same_claim_boundary_without_overclaiming(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_root = root / "case"
            case_root.mkdir()
            (case_root / "image.png").write_bytes(_png())
            (case_root / "voice.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")

            payload = build_case_report(case_root, artifact_root=root / "artifacts", pixel_mode="off", threshold=50, extract_videos=False)
            md_out = root / "report.md"
            html_out = root / "report.html"
            write_case_report_markdown(md_out, payload)
            write_case_report_html(html_out, payload)

            markdown = md_out.read_text(encoding="utf-8")
            html = html_out.read_text(encoding="utf-8")

        claim_boundary = _mapping(payload["claim_boundary"])
        honesty = _mapping(payload["claim_honesty"])
        honesty_boundary = _mapping(honesty["claim_boundary"])

        self.assertEqual(honesty_boundary, claim_boundary)
        self.assertIn("## Claim Boundary", markdown)
        self.assertIn("Reason codes", markdown)
        self.assertIn("Lane Uncertainty", markdown)
        self.assertIn("Claim Boundary", html)
        self.assertIn("sample-only", html)
        self.assertFalse(has_affirmative_certainty_language(markdown))
        self.assertFalse(has_affirmative_certainty_language(html))

    def test_w9_case_report_shows_conflict_and_why_not_stronger(self) -> None:
        payload: dict[str, object] = {
            "verdict": {"label": "suspicious", "confidence": "low", "why_not_stronger": []},
            "claim_strength": {"level": "L3", "allowed_phrases": []},
            "claim_honesty": {"unsupported_lanes": [], "why_not_stronger": []},
            "limitations": [],
            "file_evidence": [],
            "evidence_cards": [],
            "scan": {
                "top_items": [
                    {
                        "path": "conflict.png",
                        "result": {
                            "explanation": {
                                "fusion_policy": {
                                    "review_needed": True,
                                    "conflicts": ["conflict_passive_model_vs_verified_non_synthetic_provenance"],
                                    "w9_contract": {
                                        "case_verdict_band": "positive provenance signal",
                                        "capped_claim_level": "L1",
                                        "weakest_required_modality_gate": "L1",
                                        "lane_results": [
                                            {
                                                "lane": "image",
                                                "status": "present",
                                                "evidence_class": "model_signal",
                                                "gate": "L3",
                                                "threshold": 67,
                                                "confidence_interval": "not_available",
                                                "limitations": ["video gate caps case verdict"],
                                            },
                                            {
                                                "lane": "provenance",
                                                "status": "present",
                                                "evidence_class": "positive_provenance_signal",
                                                "gate": "L5",
                                                "threshold": "verifier_signature",
                                                "confidence_interval": "not_applicable",
                                                "limitations": ["does not override pixel/audio model evidence"],
                                            },
                                        ],
                                        "conflict_explanation": "model evidence conflicts with positive provenance; review_needed",
                                        "why_not_stronger": ["weakest required modality gate is L1"],
                                    },
                                }
                            }
                        },
                    }
                ]
            },
        }

        attach_case_explanation(payload)
        markdown = "\n".join(case_explanation_markdown_lines(payload))

        boundary = _mapping(payload["claim_boundary"])
        w9 = _mapping(boundary["w9_case_verdict"])

        self.assertEqual(w9["case_verdict_band"], "positive provenance signal")
        self.assertEqual(w9["capped_claim_level"], "L1")
        self.assertEqual(boundary["claim_strength_level"], "L1")
        self.assertTrue(w9["review_needed"])
        self.assertIn("conflict_passive_model_vs_verified_non_synthetic_provenance", _strings(w9["conflicts"]))
        self.assertIn("Claim strength: `L1`", markdown)
        self.assertIn("positive provenance signal", markdown)
        self.assertIn("weakest required modality gate is L1", markdown)
        self.assertIn("review_needed", markdown)


if __name__ == "__main__":
    unittest.main()
