from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.provenance import build_content_provenance_report, inspect_content_provenance
from deepfake_lens.tests.provenance_task9_helpers import dict_list as _dict_list
from deepfake_lens.tests.provenance_task9_helpers import dict_value as _dict_value
from deepfake_lens.tests.provenance_task9_helpers import int_value as _int_value
from deepfake_lens.tests.provenance_task9_helpers import png as _png
from deepfake_lens.tests.provenance_task9_helpers import str_value as _str_value
from deepfake_lens.tests.provenance_task9_helpers import write_executable as _write_executable


class ContentProvenanceW6Test(unittest.TestCase):
    def test_w6_verified_positive_when_official_c2pa_and_watermark_verify(self) -> None:
        # Given: a local file and fake official verifiers with structured positive output.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "verified-positive.png"
            _ = image.write_bytes(_png())
            c2pa = _fake_verifier(
                root / "fake-c2pa",
                '{"status":"verified","verified":true,"claim_generator":"CAI Camera","trust":{"status":"trusted"},"signer":"CAI Test Signer","digital_source_type":"trainedAlgorithmicMedia"}',
            )
            watermark = _fake_verifier(root / "fake-watermark", '{"provider":"SynthID","detected":true,"status":"verified","model":"Imagen"}')

            # When: content provenance is inspected with the local verifier commands.
            report = inspect_content_provenance(image, use_official_verifiers=True, c2pa_tool=str(c2pa), watermark_command=f"{watermark} {{path}}")

            # Then: W6 exposes a trusted positive signal without dropping audit hashes.
            self.assertEqual(report["w6_state"], "verified_positive")
            self.assertEqual(report["w6_claim_level"], "L5")
            self.assertTrue(report["positive_signal_allowed"])
            self.assertEqual(report["absence_interpretation"], "not_absent")
            self.assertEqual(report["conflict_policy"], "no_conflict")
            self.assertEqual(len(_str_value(_dict_value(report["c2pa_verification"])["raw_output_sha256"])), 64)
            self.assertEqual(len(_str_value(_dict_value(report["watermark_verification"])["raw_output_sha256"])), 64)

    def test_w6_sidecar_presence_stays_present_unverified(self) -> None:
        # Given: a sidecar that claims verified status without official raw verifier hashes.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sidecar.png"
            _ = image.write_bytes(_png())
            _ = image.with_suffix(image.suffix + ".c2pa.json").write_text(
                json.dumps({"verifier": "c2patool", "verified": True, "status": "verified"}, ensure_ascii=False),
                encoding="utf-8",
            )

            # When: the file is inspected without running official verifiers.
            report = inspect_content_provenance(image)

            # Then: W6 keeps the sidecar as present but unverified.
            self.assertEqual(report["w6_state"], "present_unverified")
            self.assertEqual(report["w6_claim_level"], "source_hint")
            self.assertFalse(report["positive_signal_allowed"])

    def test_w6_tampered_verifier_output_maps_to_tampered(self) -> None:
        # Given: a fake C2PA verifier that reports invalid signature evidence.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "tampered.png"
            _ = image.write_bytes(_png())
            c2pa = _fake_verifier(root / "fake-c2pa", '{"status":"tampered","verified":false,"validation_status":["invalid signature"]}', returncode=1)

            # When: official verification is requested.
            report = inspect_content_provenance(image, use_official_verifiers=True, c2pa_tool=str(c2pa))

            # Then: the W6 state is tampered, not merely unverified.
            self.assertEqual(report["w6_state"], "tampered")
            self.assertEqual(report["conflict_policy"], "review_needed")
            self.assertFalse(report["positive_signal_allowed"])

    def test_w6_missing_verifier_is_tool_unavailable(self) -> None:
        # Given: official verification is requested with a missing executable.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "tool-missing.png"
            _ = image.write_bytes(_png())

            # When: provenance is inspected.
            report = inspect_content_provenance(image, use_official_verifiers=True, c2pa_tool=str(root / "missing-c2pa"))

            # Then: W6 reports verifier absence explicitly and never treats it as clean.
            self.assertEqual(report["w6_state"], "tool_unavailable")
            self.assertFalse(report["available"])
            self.assertFalse(report["human_authentic_inference_allowed"])
            self.assertEqual(_dict_value(report["w6_state_counts"])["tool_unavailable"], 1)

    def test_w6_plain_file_is_not_present_and_absence_is_inconclusive(self) -> None:
        # Given: a plain image with no sidecars and no requested official verifier.
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "plain.png"
            _ = image.write_bytes(_png())

            # When: provenance is inspected.
            report = inspect_content_provenance(image)

            # Then: missing provenance is only absence of signal, not proof of human origin.
            self.assertEqual(report["w6_state"], "not_present")
            self.assertEqual(report["absence_interpretation"], "inconclusive")
            self.assertFalse(report["human_authentic_inference_allowed"])
            self.assertFalse(report["positive_signal_allowed"])

    def test_w6_malformed_verifier_output_maps_to_parse_error(self) -> None:
        # Given: a verifier process that exits successfully but emits malformed JSON.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "parse-error.png"
            _ = image.write_bytes(_png())
            c2pa = _fake_verifier(root / "fake-c2pa", '{"status":')

            # When: the verifier output is inspected.
            report = inspect_content_provenance(image, use_official_verifiers=True, c2pa_tool=str(c2pa))

            # Then: W6 exposes parse_error while retaining the raw output hash.
            self.assertEqual(report["w6_state"], "parse_error")
            self.assertEqual(_dict_value(report["c2pa_verification"])["status"], "parse_error")
            self.assertEqual(len(_str_value(_dict_value(report["c2pa_verification"])["raw_output_sha256"])), 64)

    def test_w6_conflict_between_camera_c2pa_and_synthetic_watermark_is_review_needed(self) -> None:
        # Given: C2PA verifies camera/edit history while a provider watermark verifies synthetic media.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "conflict.png"
            _ = image.write_bytes(_png())
            c2pa = _fake_verifier(
                root / "fake-c2pa",
                '{"status":"verified","verified":true,"claim_generator":"Camera App","trust":{"status":"trusted"},"signer":"Camera Signer","digital_source_type":"digitalCapture"}',
            )
            watermark = _fake_verifier(root / "fake-watermark", '{"provider":"SynthID","detected":true,"status":"verified","model":"Imagen"}')

            # When: the directory report is built.
            report = build_content_provenance_report(root, use_official_verifiers=True, c2pa_tool=str(c2pa), watermark_command=f"{watermark} {{path}}")
            item = _dict_list(report["items"])[0]
            summary = _dict_value(report["summary"])

            # Then: neither positive side is hidden and the aggregate exposes the conflict.
            self.assertEqual(item["canonical_status"], "conflict")
            self.assertEqual(item["w6_state"], "verified_positive")
            self.assertEqual(item["conflict_policy"], "review_needed")
            self.assertEqual(item["review_status"], "review_needed")
            self.assertEqual(_int_value(_dict_value(summary["w6_state_counts"])["verified_positive"]), 1)
            self.assertEqual(_int_value(summary["w6_conflicts"]), 1)
            self.assertEqual(_dict_value(_dict_value(item["c2pa_verification"])["verifier_profile"])["profile_kind"], "conflicting_evidence")
            self.assertEqual(_dict_value(_dict_value(item["watermark_verification"])["verifier_profile"])["profile_kind"], "conflicting_evidence")

    def test_external_verification_release_wording_remains_blocked_for_bounded_fixtures(self) -> None:
        # Given: separate official verifier fixtures for a positive and a negative case.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            positive = root / "positive.png"
            negative = root / "negative.png"
            _ = positive.write_bytes(_png())
            _ = negative.write_bytes(_png())
            c2pa_positive = _fake_verifier(
                root / "positive-c2pa",
                '{"status":"verified","verified":true,"trust":{"status":"trusted"},"signer":"CAI Test Signer","digital_source_type":"trainedAlgorithmicMedia"}',
            )
            watermark_negative = _fake_verifier(root / "negative-watermark", '{"provider":"SynthID","detected":false,"status":"not_detected"}')

            # When: only positive evidence is present, release wording stays blocked.
            positive_only = build_content_provenance_report(positive, use_official_verifiers=True, c2pa_tool=str(c2pa_positive))

            # Then: no external-verification-supported wording is exposed.
            positive_gate = _dict_value(positive_only["external_verification_release_gate"])
            self.assertEqual(positive_gate["status"], "blocked")
            self.assertEqual(positive_gate["wording_mode"], "external_verification_not_supported")
            self.assertEqual(positive_gate["bounded_fixture_support"], "insufficient")

            # When: the report contains non-conflicting official positive and negative verifier fixtures.
            complete = build_content_provenance_report(root, use_official_verifiers=True, c2pa_tool=str(c2pa_positive), watermark_command=f"{watermark_negative} {{path}}")

            # Then: fixture support is recorded, but release wording remains blocked by W14.
            complete_gate = _dict_value(complete["external_verification_release_gate"])
            self.assertEqual(complete_gate["status"], "blocked")
            self.assertEqual(complete_gate["wording_mode"], "external_verification_not_supported")
            self.assertEqual(complete_gate["bounded_fixture_support"], "sufficient")
            self.assertEqual(_int_value(complete_gate["official_positive_fixtures"]), 2)
            self.assertEqual(_int_value(complete_gate["official_negative_fixtures"]), 2)
            self.assertEqual(_int_value(complete_gate["conflicting_fixtures"]), 0)


def _fake_verifier(path: Path, payload: str, *, returncode: int = 0) -> Path:
    _write_executable(
        path,
        "\n".join(
            [
                "#!/bin/sh",
                "if [ \"$1\" = \"--version\" ]; then printf '%s' 'fake verifier 1.test'; exit 0; fi",
                f"printf '%s' '{payload}'",
                f"exit {returncode}",
            ]
        )
        + "\n",
    )
    return path


if __name__ == "__main__":
    _ = unittest.main()
