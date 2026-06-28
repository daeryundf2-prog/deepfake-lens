from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.provenance import build_content_provenance_report, inspect_content_provenance
from deepfake_lens.provenance_verifiers import run_c2pa_verifier, run_watermark_verifier
from deepfake_lens.tests.provenance_task9_helpers import chunk as _chunk
from deepfake_lens.tests.provenance_task9_helpers import dict_list as _dict_list
from deepfake_lens.tests.provenance_task9_helpers import dict_value as _dict_value
from deepfake_lens.tests.provenance_task9_helpers import int_value as _int_value
from deepfake_lens.tests.provenance_task9_helpers import png as _png
from deepfake_lens.tests.provenance_task9_helpers import str_value as _str_value
from deepfake_lens.tests.provenance_task9_helpers import write_executable as _write_executable


class ContentProvenanceTask9AuditTest(unittest.TestCase):
    def test_content_provenance_records_sidecar_and_verifier_audit_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "verified.png"
            _ = image.write_bytes(_png(_chunk(b"tEXt", b"ContentCredentials\x00claim_generator=OpenAI Sora ai generated SynthID")))
            _ = image.with_suffix(image.suffix + ".c2pa.json").write_text(
                json.dumps(
                    {
                        "verifier": "c2patool",
                        "verifier_version": "c2patool 0.test",
                        "verified": True,
                        "status": "verified",
                        "claim_generator": "OpenAI Sora",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            fake_c2pa = root / "fake-c2pa"
            _write_executable(
                fake_c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool 0.test'; exit 0; fi",
                        "printf '%s' '{\"verifier\":\"c2patool\",\"verified\":true,\"status\":\"verified\",\"claim_generator\":\"OpenAI\"}'",
                    ]
                )
                + "\n",
            )
            fake_watermark = root / "fake-watermark"
            _write_executable(
                fake_watermark,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'SynthID verifier 1.test'; exit 0; fi",
                        "printf '%s' '{\"provider\":\"SynthID\",\"detected\":true,\"status\":\"verified\"}'",
                    ]
                )
                + "\n",
            )

            report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
                watermark_command=f"{fake_watermark} {{path}}",
            )

            self.assertEqual(report["status"], "verified")
            evidence = _dict_list(report["verification_evidence"])
            sidecar = next(item for item in evidence if item.get("source") == "sidecar")
            self.assertEqual(sidecar["status"], "present_unverified")
            self.assertEqual(len(_str_value(sidecar["sidecar_sha256"])), 64)
            self.assertEqual(len(_str_value(sidecar["payload_sha256"])), 64)
            c2pa = next(item for item in evidence if item.get("source") == "official_verifier" and item.get("kind") == "c2pa_trust")
            self.assertEqual(c2pa["status"], "verified")
            self.assertEqual(len(_str_value(c2pa["command_sha256"])), 64)
            self.assertEqual(len(_str_value(c2pa["raw_output_sha256"])), 64)
            self.assertEqual(len(_str_value(c2pa["payload_sha256"])), 64)
            c2pa_version = _dict_value(c2pa["verifier_version"])
            self.assertEqual(c2pa_version["status"], "ok")
            self.assertEqual(len(_str_value(c2pa_version["raw_output_sha256"])), 64)
            watermark = next(item for item in evidence if item.get("source") == "official_verifier" and item.get("kind") == "provider_watermark")
            self.assertEqual(watermark["status"], "verified")
            self.assertEqual(len(_str_value(watermark["raw_output_sha256"])), 64)

            aggregate = build_content_provenance_report(
                root,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
                watermark_command=f"{fake_watermark} {{path}}",
            )
            aggregate_summary = _dict_value(aggregate["summary"])
            self.assertGreaterEqual(_int_value(aggregate_summary["verification_evidence_items"]), 3)
            self.assertEqual(aggregate_summary["official_verifier_verified"], 1)

    def test_missing_verifier_and_missing_watermark_are_explicitly_not_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "plain.png"
            _ = image.write_bytes(_png())
            missing_c2pa = root / "missing-c2pa"
            negative_watermark = root / "negative-watermark"
            _write_executable(
                negative_watermark,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'SynthID verifier 1.test'; exit 0; fi",
                        "printf '%s' '{\"provider\":\"SynthID\",\"detected\":false,\"status\":\"not_detected\"}'",
                    ]
                )
                + "\n",
            )

            c2pa_result = run_c2pa_verifier(image, tool=str(missing_c2pa))
            self.assertEqual(c2pa_result["status"], "unsupported")
            self.assertEqual(c2pa_result["limitation_code"], "verifier_missing")
            watermark_result = run_watermark_verifier(image, command_template=f"{negative_watermark} {{path}}")
            self.assertEqual(watermark_result["status"], "missing")

            report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(missing_c2pa),
                watermark_command=f"{negative_watermark} {{path}}",
            )

            self.assertEqual(report["status"], "missing")
            self.assertFalse(report["official_verifier_used"])
            self.assertEqual(_dict_value(report["c2pa_verification"])["status"], "unsupported")
            self.assertEqual(_dict_value(report["watermark_verification"])["status"], "missing")
            self.assertFalse(
                any(
                    item.get("status") == "verified"
                    for item in _dict_list(report["verification_evidence"])
                    if item.get("source") == "official_verifier"
                )
            )
            self.assertEqual(report["report_state"], "provenance_verifier_unavailable")
            lanes = _dict_value(report["provenance_evidence_lanes"])
            absence = _dict_value(lanes["absence"])
            self.assertFalse(absence["human_authentic_inference_allowed"])
            c2pa_lane = _dict_value(lanes["c2pa_content_credentials"])
            self.assertEqual(c2pa_lane["state"], "provenance_verifier_unavailable")

    def test_verifier_profiles_distinguish_command_provider_unsupported_and_missing_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "profiles.png"
            _ = image.write_bytes(_png())
            c2pa = root / "local-c2pa"
            _write_executable(
                c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool 4.test'; exit 0; fi",
                        "printf '%s' '{\"status\":\"verified\",\"verified\":true,\"trust\":{\"status\":\"trusted\"},\"signer\":\"CAI Test Signer\"}'",
                    ]
                )
                + "\n",
            )
            watermark = root / "provider-watermark"
            _write_executable(
                watermark,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'SynthID verifier 2.test'; exit 0; fi",
                        "printf '%s' '{\"provider\":\"SynthID\",\"detected\":false,\"status\":\"not_detected\"}'",
                    ]
                )
                + "\n",
            )

            report = inspect_content_provenance(image, use_official_verifiers=True, c2pa_tool=str(c2pa), watermark_command=f"{watermark} {{path}}")
            c2pa_profile = _dict_value(_dict_value(report["c2pa_verification"])["verifier_profile"])
            watermark_profile = _dict_value(_dict_value(report["watermark_verification"])["verifier_profile"])
            unsupported = run_watermark_verifier(image, command_template=None)
            missing = run_c2pa_verifier(image, tool=str(root / "missing-c2pa"))

            self.assertEqual(c2pa_profile["profile_kind"], "local_command")
            self.assertEqual(watermark_profile["profile_kind"], "provider_scoped_external_verifier")
            self.assertFalse(watermark_profile["live_provider_call_allowed"])
            self.assertEqual(_dict_value(unsupported["verifier_profile"])["profile_kind"], "unsupported")
            self.assertEqual(_dict_value(missing["verifier_profile"])["profile_kind"], "missing_tool")


if __name__ == "__main__":
    _ = unittest.main()
