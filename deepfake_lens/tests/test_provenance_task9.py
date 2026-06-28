from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.claims import CLAIM_LEVELS, build_claim_policy_report
from deepfake_lens.provenance import inspect_content_provenance
from deepfake_lens.provenance_verifiers import run_c2pa_verifier, run_watermark_verifier
from deepfake_lens.tests.provenance_task9_helpers import dict_list as _dict_list
from deepfake_lens.tests.provenance_task9_helpers import dict_value as _dict_value
from deepfake_lens.tests.provenance_task9_helpers import png as _png
from deepfake_lens.tests.provenance_task9_helpers import str_list as _str_list
from deepfake_lens.tests.provenance_task9_helpers import str_value as _str_value
from deepfake_lens.tests.provenance_task9_helpers import write_executable as _write_executable


class ContentProvenanceTask9Test(unittest.TestCase):
    def test_simulated_sidecar_cannot_set_verified_provenance_without_raw_official_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "simulated.png"
            _ = image.write_bytes(_png())
            _ = image.with_suffix(image.suffix + ".c2pa.json").write_text(
                json.dumps(
                    {
                        "verifier": "c2patool",
                        "verified": True,
                        "status": "verified",
                        "claim_generator": "Fake Generator",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            report = inspect_content_provenance(image)

            self.assertEqual(report["status"], "present_unverified")
            self.assertFalse(report["official_verifier_used"])
            sidecar = next(item for item in _dict_list(report["verification_evidence"]) if item.get("source") == "sidecar")
            self.assertEqual(sidecar["status"], "present_unverified")
            self.assertFalse(sidecar["official_verifier_used"])
            self.assertIn("imported_sidecar_not_trust_verification", _str_value(sidecar["limitation_code"]))

            scan_path = root / "scan.json"
            _ = scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(image),
                                "result": {
                                    "content_provenance": report,
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            policy = build_claim_policy_report(scan_path=scan_path)
            provenance_level = _dict_value(_dict_value(policy["claim_levels"])["provenance_verified"])
            self.assertFalse(provenance_level["allowed"])
            self.assertNotEqual(policy["max_allowed_level"], "provenance_verified")

    def test_official_verifier_positive_records_scope_signer_trust_and_raw_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "official.png"
            _ = image.write_bytes(_png())
            fake_c2pa = root / "fake-c2pa"
            _write_executable(
                fake_c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool 1.test'; exit 0; fi",
                        "printf '%s' '{\"verifier\":\"c2patool\",\"verified\":true,\"status\":\"verified\",\"claim_generator\":\"Google Imagen\",\"signer\":\"CAI Test Signer\",\"trust\":{\"status\":\"trusted\"},\"digital_source_type\":\"trainedAlgorithmicMedia\"}'",
                    ]
                )
                + "\n",
            )

            report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
            )

            c2pa = _dict_value(report["c2pa_verification"])
            self.assertEqual(c2pa["status"], "verified")
            self.assertEqual(c2pa["verifier"], "c2patool")
            self.assertEqual(c2pa["provider_scope"], "c2pa_content_credentials")
            self.assertEqual(c2pa["trusted_signer_status"], "trusted")
            self.assertEqual(c2pa["signer"], "CAI Test Signer")
            self.assertEqual(c2pa["tool_or_model"], "Google Imagen")
            self.assertEqual(c2pa["digital_source_type"], "trainedAlgorithmicMedia")
            self.assertEqual(len(_str_value(c2pa["raw_output_sha256"])), 64)

    def test_official_verifier_hashes_raw_output_and_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "official-failclosed.png"
            _ = image.write_bytes(_png())
            fake_c2pa = root / "fake-c2pa"
            _write_executable(
                fake_c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool 3.test'; exit 0; fi",
                        "printf '%s' '{\"verifier\":\"c2patool\",\"verified\":true,\"status\":\"verified\",\"claim_generator\":\"Adobe Firefly\",\"trust\":{\"status\":\"trusted\"},\"signer\":\"CAI Test Signer\"}'",
                    ]
                )
                + "\n",
            )
            slow_c2pa = root / "slow-c2pa"
            _write_executable(
                slow_c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool slow.test'; exit 0; fi",
                        "sleep 1",
                        "printf '%s' '{\"status\":\"verified\",\"verified\":true}'",
                    ]
                )
                + "\n",
            )
            missing_c2pa = root / "missing-c2pa"

            verified = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
            )

            allowed_statuses = {"verified", "present_unverified", "missing", "unsupported", "error"}
            c2pa = _dict_value(verified["c2pa_verification"])
            self.assertIn(c2pa["status"], allowed_statuses)
            self.assertEqual(c2pa["status"], "verified")
            self.assertEqual(len(_str_value(c2pa["raw_output_sha256"])), 64)
            self.assertEqual(len(_str_value(c2pa["command_sha256"])), 64)
            self.assertEqual(c2pa["timeout_status"], "completed")
            self.assertEqual(c2pa["privacy_classification"], "local_file_path_only")
            trust_anchor = _dict_value(c2pa["trust_anchor_config"])
            self.assertFalse(trust_anchor["credentials_bundled"])
            self.assertEqual(trust_anchor["mode"], "verifier_default_trust_store")
            command_provenance = _dict_value(c2pa["command_provenance"])
            self.assertEqual(command_provenance["executable"], str(fake_c2pa))
            self.assertEqual(len(_str_value(command_provenance["command_sha256"])), 64)

            missing = run_c2pa_verifier(image, tool=str(missing_c2pa))
            self.assertIn(missing["status"], allowed_statuses)
            self.assertEqual(missing["status"], "unsupported")
            self.assertEqual(missing["availability_status"], "not_available")
            self.assertEqual(missing["timeout_status"], "not_attempted")
            self.assertEqual(missing["privacy_classification"], "local_file_path_only")

            timed_out = run_c2pa_verifier(image, tool=str(slow_c2pa), timeout_seconds=0.1)
            self.assertIn(timed_out["status"], allowed_statuses)
            self.assertEqual(timed_out["status"], "error")
            self.assertEqual(timed_out["timeout_status"], "timed_out")
            self.assertEqual(timed_out["limitation_code"], "verifier_timeout")

            missing_report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(missing_c2pa),
            )
            scan_path = root / "missing-scan.json"
            _ = scan_path.write_text(
                json.dumps({"items": [{"path": str(image), "result": {"content_provenance": missing_report}}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            policy = build_claim_policy_report(scan_path=scan_path)
            provenance_level = _dict_value(_dict_value(policy["claim_levels"])[CLAIM_LEVELS[-1]])
            self.assertFalse(provenance_level["allowed"])
            self.assertNotEqual(policy["max_allowed_level"], "provenance_verified")

    def test_c2pa_result_records_manifest_summary_and_signer_trust_limitations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "c2pa-untrusted.png"
            _ = image.write_bytes(_png())
            fake_c2pa = root / "fake-c2pa"
            _write_executable(
                fake_c2pa,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'c2patool 2.test'; exit 0; fi",
                        "printf '%s' '{\"verifier\":\"c2patool\",\"verified\":true,\"status\":\"verified\",\"claim_generator\":\"OpenAI Sora\",\"validation_status\":[],\"manifest\":{\"claim_generator\":\"OpenAI Sora\",\"title\":\"fixture\"},\"trust\":{\"status\":\"unknown\"},\"signer\":\"\"}'",
                    ]
                )
                + "\n",
            )

            report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
            )

            c2pa = _dict_value(report["c2pa_verification"])
            self.assertEqual(c2pa["status"], "verified")
            self.assertEqual(_dict_value(c2pa["manifest_validation"])["status"], "valid")
            self.assertEqual(_dict_value(c2pa["json_summary"])["claim_generator"], "OpenAI Sora")
            self.assertIn("signer_identity_not_confirmed", _str_list(c2pa["signer_trust_limitations"]))
            lanes = _dict_value(report["provenance_evidence_lanes"])
            c2pa_lane = _dict_value(lanes["c2pa_content_credentials"])
            self.assertEqual(c2pa_lane["state"], "provenance_present_but_untrusted")
            self.assertEqual(c2pa_lane["claim_ceiling"], "source_hint")

    def test_provider_slots_require_operator_supplied_verifier_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "openai-sidecar.png"
            _ = image.write_bytes(_png())
            _ = image.with_suffix(image.suffix + ".provenance.json").write_text(
                json.dumps(
                    {
                        "provider": "OpenAI",
                        "verified": True,
                        "status": "verified",
                        "claim_generator": "Sora",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            sidecar_only = inspect_content_provenance(image)
            slots = _dict_value(sidecar_only["provider_provenance_slots"])
            openai_slot = _dict_value(slots["openai_public_provenance"])
            self.assertEqual(openai_slot["state"], "provenance_present_but_untrusted")
            self.assertFalse(openai_slot["verified"])

            fake_openai = root / "fake-openai-verifier"
            _write_executable(
                fake_openai,
                "\n".join(
                    [
                        "#!/bin/sh",
                        "if [ \"$1\" = \"--version\" ]; then printf '%s' 'OpenAI provenance verifier 1.test'; exit 0; fi",
                        "printf '%s' '{\"provider\":\"OpenAI\",\"detected\":true,\"status\":\"verified\",\"model\":\"Sora\"}'",
                    ]
                )
                + "\n",
            )

            verified = inspect_content_provenance(
                image,
                watermark_command=f"{fake_openai} {{path}}",
            )
            verified_openai = _dict_value(_dict_value(verified["provider_provenance_slots"])["openai_public_provenance"])
            self.assertEqual(verified_openai["state"], "provenance_verified")
            self.assertTrue(verified_openai["verified"])

    def test_malformed_watermark_template_fails_closed_without_verified_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "malformed-template.png"
            _ = image.write_bytes(_png())

            result = run_watermark_verifier(image, command_template="fixture-verifier {missing_key}")

        self.assertNotEqual(result["status"], "verified")
        self.assertEqual(result["availability_status"], "template_invalid")
        self.assertEqual(result["limitation_code"], "invalid_verifier_template")
        self.assertEqual(result["timeout_status"], "not_attempted")


if __name__ == "__main__":
    _ = unittest.main()
