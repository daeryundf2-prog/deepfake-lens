"""Tests for the C2PA forensics module.

The byte-scan fallback assertions pin the HONEST behavior: marker strings
are reference-level hints, never manifest validation, and SynthID is never
"detected" from bytes (it is a pixel-domain watermark). The SDK tests run
only when c2pa-python is installed (pip install 'deepfake-lens[provenance]').
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from deepfake_lens.c2pa import (
    MetadataForensicAnalysis,
    ProvenanceRecord,
    analyze_metadata_forensic,
    validate_c2pa_manifest,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
C2PA_FIXTURES = REPO_ROOT / "fixtures" / "c2pa-test"


def _has_c2pa_sdk() -> bool:
    try:
        import c2pa  # noqa: F401

        return True
    except ImportError:
        return False


class MetadataForensicAnalysisTest(unittest.TestCase):
    """Test cases for metadata forensic analysis functions."""

    def test_nonexistent_file_returns_error(self) -> None:
        """Analysis of nonexistent file should return error analysis."""
        result = analyze_metadata_forensic(Path("/nonexistent/file.jpg"))
        self.assertEqual(result.score, 0)
        self.assertEqual(result.band, "unknown")
        self.assertIn("존재하지 않습니다", result.verdict)

    def test_empty_file_returns_error(self) -> None:
        """Analysis of empty file should return error analysis."""
        tmp_path = Path(tempfile.gettempdir()) / "empty.txt"
        tmp_path.write_bytes(b"")
        result = analyze_metadata_forensic(tmp_path)
        self.assertEqual(result.score, 0)
        self.assertIn("비어 있습니다", result.verdict)
        tmp_path.unlink(missing_ok=True)

    def test_analysis_returns_dataclass(self) -> None:
        """Analysis should return a MetadataForensicAnalysis dataclass."""
        result = analyze_metadata_forensic(Path("nonexistent.jpg"))
        self.assertIsInstance(result, MetadataForensicAnalysis)

    def test_to_json_returns_dict(self) -> None:
        """to_json should return a dictionary."""
        result = analyze_metadata_forensic(Path("nonexistent.jpg"))
        data = result.to_json()
        self.assertIsInstance(data, dict)
        self.assertIn("score", data)
        self.assertIn("band", data)
        self.assertIn("verdict", data)
        self.assertIn("has_c2pa", data)
        self.assertIn("has_synthid", data)
        self.assertIn("has_watermark", data)

    def test_c2pa_marker_is_reference_level_hint(self) -> None:
        """Without the SDK, a byte-marker match is a hint, not manifest
        validation: the signal wording must say so and its weight stays low.
        With the SDK installed the result is authoritative — a bare marker
        string is not a manifest, so has_c2pa stays False."""
        tmp_path = Path(tempfile.gettempdir()) / "test_c2pa_marker.jpg"
        tmp_path.write_bytes(b"\xff\xd8" + b"\x00" * 100 + b"c2pa" + b"\x00" * 100)
        try:
            result = analyze_metadata_forensic(tmp_path)
            if _has_c2pa_sdk():
                self.assertFalse(result.has_c2pa)
                return
            self.assertTrue(result.has_c2pa)
            self.assertGreater(result.score, 0)
            self.assertLessEqual(result.score, 10)  # reference weight only
            c2pa_signals = [s for s in result.signals if "C2PA" in s.title]
            self.assertTrue(c2pa_signals)
            self.assertIn("문자열", c2pa_signals[0].title)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_google_metadata_never_claims_synthid(self) -> None:
        """Google tool strings are attribution hints; SynthID (a pixel-domain
        watermark) must never be reported as detected from bytes."""
        tmp_path = Path(tempfile.gettempdir()) / "test_synthid.jpg"
        context = b"This is a SynthID watermark from Google for AI generated content verification and provenance tracking. " + b"\x00" * 20
        tmp_path.write_bytes(b"\xff\xd8" + b"\x00" * 50 + context)
        try:
            result = analyze_metadata_forensic(tmp_path)
            self.assertFalse(result.has_synthid)
            self.assertTrue(any("SynthID" in line for line in result.limitations))
            google_records = [r for r in result.provenance_records if r.provider == "Google"]
            self.assertTrue(google_records)
            self.assertEqual(google_records[0].standard, "ToolMetadata")
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_watermark_marker_is_tool_attribution(self) -> None:
        """Tool strings in metadata are attribution hints, not cryptographic
        watermark verification."""
        tmp_path = Path(tempfile.gettempdir()) / "test_watermark.jpg"
        tmp_path.write_bytes(b"\xff\xd8" + b"\x00" * 100 + b"Adobe Firefly" + b"\x00" * 100)
        try:
            result = analyze_metadata_forensic(tmp_path)
            self.assertTrue(result.has_watermark)
            self.assertLessEqual(result.score, 25)
            tool_signals = [s for s in result.signals if "식별 문자열" in s.title]
            self.assertTrue(tool_signals)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_provenance_record_dataclass(self) -> None:
        """ProvenanceRecord should be a valid dataclass."""
        record = ProvenanceRecord(
            standard="C2PA",
            provider="CAI",
            signed=True,
            claim_url="https://example.com",
            details={"key": "value"},
        )
        self.assertEqual(record.standard, "C2PA")
        self.assertEqual(record.provider, "CAI")
        self.assertTrue(record.signed)
        self.assertEqual(record.claim_url, "https://example.com")

    def test_provenance_record_to_json(self) -> None:
        """ProvenanceRecord to_json should return a dictionary."""
        record = ProvenanceRecord(
            standard="C2PA",
            provider="CAI",
            signed=True,
            claim_url=None,
            details={},
        )
        data = record.to_json()
        self.assertIsInstance(data, dict)
        self.assertIn("standard", data)
        self.assertIn("provider", data)
        self.assertIn("signed", data)


class C2paStatusTest(unittest.TestCase):
    def test_reader_error_is_not_absence(self) -> None:
        path = C2PA_FIXTURES / "signed-c2pa.png"
        sdk = SimpleNamespace(Reader=Mock(side_effect=OSError("reader failed")))
        with patch.dict("sys.modules", {"c2pa": sdk}):
            summary = validate_c2pa_manifest(path)
            analysis = analyze_metadata_forensic(path)
        self.assertEqual(summary["status"], "unavailable")
        self.assertFalse(summary["present"])
        self.assertEqual(analysis.band, "unknown")
        self.assertIn("reader failed", analysis.verdict)
        self.assertNotIn("출처 표준 메타데이터가 발견되지 않았습니다.", analysis.limitations)

    def test_validation_error_preserves_presence_and_cause(self) -> None:
        reader = Mock()
        reader.get_validation_state.side_effect = RuntimeError("validation failed")
        sdk = SimpleNamespace(Reader=Mock(return_value=reader))
        with patch.dict("sys.modules", {"c2pa": sdk}):
            analysis = analyze_metadata_forensic(C2PA_FIXTURES / "signed-c2pa.png")
        self.assertTrue(analysis.has_c2pa)
        self.assertEqual(analysis.provenance_records[0].details["status"], "unavailable")
        self.assertTrue(any("validation failed" in note for note in analysis.limitations))
        reader.close.assert_called_once()

    def test_valid_state_is_case_insensitive(self) -> None:
        reader = Mock()
        sdk = SimpleNamespace(Reader=Mock(return_value=reader))
        with patch.dict("sys.modules", {"c2pa": sdk}):
            for state in ("Valid", "valid"):
                reader.get_validation_state.return_value = state
                summary = validate_c2pa_manifest("synthetic.png")
                self.assertEqual(summary["status"], "valid")
                self.assertEqual(summary["state"], state)

    def test_valid_manifest_with_untrusted_signer_is_not_fully_verified(self) -> None:
        from deepfake_lens.enhanced_forensics import analyze_forensic

        reader = Mock()
        reader.get_validation_state.return_value = "Valid"
        reader.get_validation_results.return_value = {
            "activeManifest": {"failure": [{"code": "signingCredential.untrusted"}]},
        }
        path = C2PA_FIXTURES / "signed-c2pa.png"
        with patch.dict("sys.modules", {"c2pa": SimpleNamespace(Reader=lambda _: reader)}):
            analysis = analyze_metadata_forensic(path)
            report = analyze_forensic(path)
        self.assertIn("C2PA 매니페스트 검증 미완료", [signal.title for signal in analysis.signals])
        evidence = next(e for e in report.evidences if e.evidence_type == "c2pa_manifest")
        self.assertEqual(evidence.confidence, 0.5)

    def test_unsupported_format_is_not_an_sdk_failure(self) -> None:
        # The SDK raises NotSupported for formats that cannot carry a
        # manifest it reads (BMP, MKV, HWP, TXT ...). That is "no manifest",
        # not a failed validation that should turn the file "unknown".
        class C2paError(Exception):
            pass

        class NotSupported(C2paError):
            pass

        class ManifestNotFound(C2paError):
            pass

        C2paError.NotSupported = NotSupported  # type: ignore[attr-defined]
        C2paError.ManifestNotFound = ManifestNotFound  # type: ignore[attr-defined]
        sdk = SimpleNamespace(
            C2paError=C2paError,
            Reader=Mock(side_effect=NotSupported("NotSupported: type is unsupported")),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.txt"
            path.write_text("synthetic text", encoding="utf-8")
            with patch.dict("sys.modules", {"c2pa": sdk}):
                summary = validate_c2pa_manifest(path)
                analysis = analyze_metadata_forensic(path)
        self.assertEqual(summary["status"], "absent")
        self.assertNotEqual(analysis.band, "unknown")
        self.assertIn("출처 표준 메타데이터가 발견되지 않았습니다.", analysis.limitations)
        self.assertFalse(any("SDK 오류" in note for note in analysis.limitations))


class C2paSdkValidationTest(unittest.TestCase):
    """Real manifest validation via the official SDK (needs the extra).

    The vendored fixture is signed by a test-only CA that is NOT in the
    SDK's default trust store, so the deterministic, meaningful behavior to
    pin is: the manifest is read and reported faithfully, and an untrusted
    signer is surfaced as an incomplete validation — never as success.
    (Adding the vendored CA to a deployment trust store is an operator
    concern; see fixtures/c2pa-test/README.md.)
    """

    @unittest.skipUnless(_has_c2pa_sdk(), "c2pa-python not installed")
    def test_signed_fixture_manifest_is_read_and_reported(self) -> None:
        summary = validate_c2pa_manifest(C2PA_FIXTURES / "signed-c2pa.png")
        self.assertIsNotNone(summary)
        self.assertTrue(summary["present"])
        self.assertIn(str(summary["state"]).lower(), {"valid", "validwithwarnings", "invalid", "untrusted"})
        self.assertTrue(summary["signature"])
        self.assertEqual(summary["signature"]["common_name"], "DeepfakeLensTestSigner")
        self.assertIn("signingCredential.untrusted", summary["failure_codes"])
        self.assertFalse(summary["trusted"])

        analysis = analyze_metadata_forensic(C2PA_FIXTURES / "signed-c2pa.png")
        self.assertTrue(analysis.has_c2pa)
        validated = [s for s in analysis.signals if s.title == "C2PA 매니페스트 검증됨"]
        incomplete = [s for s in analysis.signals if s.title == "C2PA 매니페스트 검증 미완료"]
        # Untrusted signer: must NOT claim full validation.
        self.assertFalse(validated)
        self.assertTrue(incomplete)
        provenance = [r for r in analysis.provenance_records if r.standard == "C2PA"]
        self.assertTrue(provenance and provenance[0].details["state"])

    @unittest.skipUnless(_has_c2pa_sdk(), "c2pa-python not installed")
    def test_unsigned_image_reports_absent_manifest(self) -> None:
        plain = REPO_ROOT / "fixtures" / "benchmark" / "ai-like-gradient.png"
        summary = validate_c2pa_manifest(plain)
        self.assertIsNotNone(summary)
        self.assertFalse(summary["present"])
        self.assertEqual(summary["status"], "absent")

    @unittest.skipUnless(_has_c2pa_sdk(), "c2pa-python not installed")
    def test_unsupported_image_format_reports_absent_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bmp = Path(tmp) / "plain.bmp"
            # 1x1 24-bit BMP: the SDK does not read C2PA from BMP at all.
            pixel_row = b"\x00\x00\xff\x00"
            header = b"BM" + (54 + len(pixel_row)).to_bytes(4, "little") + bytes(4) + (54).to_bytes(4, "little")
            info = (40).to_bytes(4, "little") + (1).to_bytes(4, "little") * 2 + (1).to_bytes(2, "little") \
                + (24).to_bytes(2, "little") + bytes(24)
            bmp.write_bytes(header + info + pixel_row)
            summary = validate_c2pa_manifest(bmp)
            analysis = analyze_metadata_forensic(bmp)
        self.assertEqual(summary["status"], "absent")
        self.assertNotEqual(analysis.band, "unknown")

    @unittest.skipUnless(_has_c2pa_sdk(), "c2pa-python not installed")
    def test_untrusted_signer_is_reported_not_fabricated(self) -> None:
        """Without the vendored CA in the trust store the SDK state is not
        'valid' and the analysis must say so instead of claiming success."""
        analysis = analyze_metadata_forensic(C2PA_FIXTURES / "signed-c2pa.png")
        self.assertTrue(analysis.has_c2pa)
        incomplete = [s for s in analysis.signals if s.title == "C2PA 매니페스트 검증 미완료"]
        self.assertTrue(incomplete)

    @unittest.skipUnless(_has_c2pa_sdk(), "c2pa-python not installed")
    def test_video_container_parses_for_manifest(self) -> None:
        """MP4 is a supported C2PA container — the SDK must parse it and
        report 'no manifest' (not None, which would mean it couldn't run)."""
        import struct
        import tempfile

        # Minimal valid-ish mp4: ftyp box + free box — enough for the SDK
        # to open the container and find no JUMBF manifest.
        ftyp = bytes(24)[:4] + b"ftypmp42" + bytes(8) + b"mp42isom"
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "clip.mp4"
            mp4.write_bytes(ftyp + (8).to_bytes(4, "big") + b"free")
            summary = validate_c2pa_manifest(mp4)
        self.assertIsNotNone(summary)
        self.assertFalse(summary["present"])


if __name__ == "__main__":
    unittest.main()
