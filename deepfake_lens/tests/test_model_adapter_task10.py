from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import object_list, object_value, string_list
from deepfake_lens.model_adapter import analyze_external_model, validate_model_profile, validate_model_stack_profile
from deepfake_lens.model_profile_inventory import build_model_profile_inventory, write_model_profile_inventory
from deepfake_lens.model_registry import build_runtime_profile, list_detector_candidates


class ModelAdapterTask10Tests(unittest.TestCase):
    def test_image_model_profiles_fail_closed_without_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sample.png"
            image.write_bytes(b"placeholder")
            onnx_profile_path = root / "missing-ai-source.json"
            hf_profile_path = root / "missing-xrayon.json"
            capcheck_profile_path = root / "missing-capcheck.json"
            ai_vs_real_profile_path = root / "missing-ai-vs-real.json"
            onnx_profile_path.write_text(
                json.dumps(build_runtime_profile("ai-source-detector-onnx", root / "missing.onnx")),
                encoding="utf-8",
            )
            hf_profile_path.write_text(
                json.dumps(build_runtime_profile("xrayon-convnext-ai-images-detector")),
                encoding="utf-8",
            )
            capcheck_profile_path.write_text(
                json.dumps(build_runtime_profile("capcheck-ai-image-hf")),
                encoding="utf-8",
            )
            ai_vs_real_profile_path.write_text(
                json.dumps(build_runtime_profile("dima806-ai-vs-real-image-hf")),
                encoding="utf-8",
            )

            onnx_payload = validate_model_profile(onnx_profile_path, image)
            hf_payload = validate_model_profile(hf_profile_path, image)
            capcheck_payload = validate_model_profile(capcheck_profile_path, image)
            ai_vs_real_payload = validate_model_profile(ai_vs_real_profile_path, image)
            hf_profile = object_value(json.loads(hf_profile_path.read_text(encoding="utf-8")))
            capcheck_profile = object_value(json.loads(capcheck_profile_path.read_text(encoding="utf-8")))
            ai_vs_real_profile = object_value(json.loads(ai_vs_real_profile_path.read_text(encoding="utf-8")))

        self.assertFalse(onnx_payload["available"])
        self.assertEqual(onnx_payload["claim_ceiling"], "unsupported")
        self.assertEqual(onnx_payload["failure_code"], "checkpoint_missing")
        self.assertEqual(onnx_payload["score"], 0)
        self.assertFalse(hf_payload["available"])
        self.assertEqual(hf_payload["claim_ceiling"], "unsupported")
        self.assertTrue(str(hf_payload["failure_code"]))
        self.assertEqual(hf_profile["runtime"], "huggingface-image-classification")
        self.assertTrue(hf_profile["local_files_only"])
        self.assertFalse(bool(hf_profile["trust_remote_code"]))
        for payload in [capcheck_payload, ai_vs_real_payload]:
            self.assertFalse(payload["available"])
            self.assertEqual(payload["claim_ceiling"], "unsupported")
            self.assertEqual(payload["score"], 0)
            self.assertIn(payload["failure_code"], {"optional_dependency_missing", "runtime_error"})
        self.assertEqual(capcheck_profile["model_id"], "capcheck/ai-image-detection")
        self.assertEqual(ai_vs_real_profile["model_id"], "dima806/ai_vs_real_image_detection")
        self.assertTrue(capcheck_profile["local_files_only"])
        self.assertTrue(ai_vs_real_profile["local_files_only"])
        self.assertFalse(bool(capcheck_profile["trust_remote_code"]))
        self.assertFalse(bool(ai_vs_real_profile["trust_remote_code"]))

    def test_w3_image_detector_candidates_expose_fail_closed_claim_metadata(self) -> None:
        payload = list_detector_candidates(focus="benchmark", media="image")
        rows: dict[str, dict[str, object]] = {}
        for row in object_list(payload["candidates"]):
            candidate = object_value(row)
            rows[str(candidate["key"])] = candidate

        expected = {
            "capcheck-ai-image-hf": ("Apache-2.0", "huggingface-image-classification profile", "candidate"),
            "dima806-ai-vs-real-image-hf": ("Apache-2.0", "huggingface-image-classification profile", "candidate"),
            "safe-ai-generated-image-detector": ("Apache-2.0", "trusted external-command research profile", "research"),
            "aide-iclr-2025": ("MIT", "trusted external-command research profile", "research"),
            "rigid-training-free-image-detector": ("Apache-2.0", "trusted external-command research profile", "research"),
        }
        self.assertGreaterEqual(set(rows), set(expected))
        for key, (license_status, adapter_target, status) in expected.items():
            candidate = rows[key]
            self.assertEqual(candidate["license_status"], license_status)
            self.assertEqual(candidate["adapter_target"], adapter_target)
            self.assertEqual(candidate["status"], status)
            self.assertIn("claim_ceiling", candidate)
            self.assertIn("dependency_status", candidate)
            self.assertIn("claim_ceiling", " ".join(string_list(candidate["notes"])))
            self.assertIn("concept drift", " ".join(string_list(candidate["limitations"])).lower())
            self.assertFalse(candidate["claimable_without_heldout_metrics"])

    def test_onnx_profile_declares_labels_and_claim_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = build_runtime_profile("ai-source-detector-onnx", root / "ai-source-detector.onnx")

        payload = list_detector_candidates(focus="benchmark")
        rows = {}
        for row in object_list(payload["candidates"]):
            candidate_row = object_value(row)
            rows[str(candidate_row["key"])] = candidate_row
        candidate = rows["ai-source-detector-onnx"]
        self.assertIn("xrayon-convnext-ai-images-detector", rows)
        self.assertEqual(candidate["source_url"], "https://huggingface.co/onnx-community/ai-source-detector-ONNX")
        self.assertEqual(candidate["license_status"], "Apache-2.0")
        self.assertEqual(candidate["commercial_use_status"], "needs_review")
        self.assertIn("dependency_status", candidate)
        self.assertEqual(candidate["claim_ceiling"], "L2 model-score-only")

        self.assertEqual(profile["output_labels"], ["stable_diffusion", "midjourney", "dalle", "real", "other_ai"])
        self.assertEqual(profile["positive_indices"], [0, 1, 2, 4])
        self.assertEqual(profile["negative_indices"], [3])
        self.assertEqual(profile["claim_ceiling"], "L2 benchmark comparison only")
        self.assertEqual(object_value(profile["license"])["status"], "Apache-2.0")
        contract = object_value(profile["profile_contract"])
        self.assertTrue(contract["fail_closed"])
        self.assertIn("claim_ceiling", contract)
        self.assertIn("output_schema", contract)

    def test_nonescape_missing_checkpoint_emits_full_failclosed_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sample.png"
            image.write_bytes(b"placeholder")
            output = root / "nonescape.json"

            completed = subprocess.run(
                [
                    sys.executable,
                    "scripts/nonescape_score.py",
                    "--image",
                    str(image),
                    "--checkpoint",
                    str(root / "missing.safetensors"),
                    "--output",
                    str(output),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(completed.returncode, 0)
        self.assertFalse(payload["available"])
        self.assertEqual(payload["failure_code"], "checkpoint_missing")
        self.assertEqual(payload["score"], 0)
        self.assertEqual(payload["confidence"], "unavailable")
        self.assertEqual(payload["claim_ceiling"], "unsupported")
        self.assertNotEqual(payload.get("is_fake"), True)

    def test_external_command_malformed_output_fails_closed_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sample.png"
            image.write_bytes(b"placeholder")
            profile = root / "profile.json"
            profile.write_text(
                json.dumps(
                    {
                        "runtime": "external-command",
                        "name": "malformed fixture",
                        "allow_external_command": True,
                        "command_template": "{python} -c \"print('not-json')\"",
                    }
                ),
                encoding="utf-8",
            )

            result = analyze_external_model(image, profile)

        if result is None:
            self.fail("external-command profile returned no analysis")
        self.assertFalse(result.available)
        self.assertEqual(result.failure_code, "malformed_output")
        self.assertEqual(result.score, 0)
        self.assertEqual(result.confidence, "unavailable")
        self.assertEqual(result.claim_ceiling, "unsupported")

    def test_external_command_timeout_fails_closed_with_specific_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sample.png"
            image.write_bytes(b"placeholder")
            profile = root / "profile.json"
            profile.write_text(
                json.dumps(
                    {
                        "runtime": "external-command",
                        "name": "timeout fixture",
                        "allow_external_command": True,
                        "timeout_seconds": 1,
                        "command_template": "{python} -c \"import time; time.sleep(2)\"",
                    }
                ),
                encoding="utf-8",
            )

            result = analyze_external_model(image, profile)

        if result is None:
            self.fail("external-command profile returned no analysis")
        self.assertFalse(result.available)
        self.assertEqual(result.failure_code, "timeout")
        self.assertEqual(result.score, 0)
        self.assertEqual(result.confidence, "unavailable")
        self.assertEqual(result.claim_ceiling, "unsupported")

    def test_checksum_mismatch_and_license_gated_profiles_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "sample.png"
            image.write_bytes(b"placeholder")
            checkpoint = root / "model.onnx"
            checkpoint.write_bytes(b"model-bytes")
            checksum_profile = root / "checksum-profile.json"
            checksum_profile.write_text(
                json.dumps(
                    {
                        "runtime": "onnx",
                        "name": "checksum fixture",
                        "checkpoint": str(checkpoint),
                        "checkpoint_sha256": "0" * 64,
                    }
                ),
                encoding="utf-8",
            )
            gated_profile = root / "gated-profile.json"
            gated_profile.write_text(
                json.dumps(
                    {
                        "runtime": "external-command",
                        "name": "license fixture",
                        "license_gated": True,
                        "allow_external_command": True,
                        "command_template": "{python} -c \"print('{\\\"score\\\": 91}')\"",
                    }
                ),
                encoding="utf-8",
            )

            checksum_result = analyze_external_model(image, checksum_profile)
            gated_result = analyze_external_model(image, gated_profile)

        if checksum_result is None or gated_result is None:
            self.fail("profile preflight returned no analysis")
        self.assertFalse(checksum_result.available)
        self.assertEqual(checksum_result.failure_code, "checksum_mismatch")
        self.assertEqual(checksum_result.claim_ceiling, "unsupported")
        self.assertFalse(gated_result.available)
        self.assertEqual(gated_result.failure_code, "license_gated")
        self.assertEqual(gated_result.claim_ceiling, "unsupported")

    def test_models_registry_marks_candidate_status_with_reason(self) -> None:
        payload = list_detector_candidates(focus="nonescape")
        candidates = object_list(payload["candidates"])

        self.assertTrue(candidates)
        for value in candidates:
            candidate = object_value(value)
            self.assertIn(candidate["profile_availability_status"], {"ready", "available", "gated", "unsupported", "sample-only"})
            self.assertTrue(str(candidate["profile_availability_reason"]))
            self.assertIn("claim_ceiling", candidate)

    def test_wave3_profile_inventory_covers_required_model_families_fail_closed(self) -> None:
        inventory = build_model_profile_inventory()
        profiles = {str(profile["key"]): profile for profile in (object_value(row) for row in object_list(inventory["profiles"]))}
        selection_policy = object_value(inventory["selection_policy"])
        required = set(
            " ".join(
                [
                    "aide-iclr-2025 ai-source-detector-onnx deepfakebench-face-xray deepfakebench-ftcn",
                    "cnndetection-forensynths dire-diffusion-reconstruction genimage-gendet dfd-video-clip-vit-hf",
                    "asvspoof-lfcc-gmm asvspoof-cqcc-gmm asvspoof-lfcc-lcnn asvspoof-rawnet2",
                    "wavlm-deepfake-audio-forensics-hf genvidbench-video-classifier c2patool-content-credentials",
                    "synthid-detector-sidecar openai-content-credentials-synthid-verifier lida-source-attribution",
                    "forensic-self-descriptions-source-attribution",
                ]
            ).split()
        )
        required_classes = set("general-ai-image-detector face-manipulation-detector video-temporal-clip-detector audio-anti-spoof-detector metadata-provenance-verifier source-attribution-model".split())
        required_fields = set("source_url license weight_source checksum_sha256 expected_modality supported_input preprocessing expected_output threshold_profile failure_mode hardware_class known_limitations local_heldout_metrics".split())

        self.assertEqual(inventory["version"], "deepfake-lens-model-profile-inventory-v1")
        self.assertGreaterEqual(set(profiles), required)
        self.assertGreaterEqual({str(object_value(row)["candidate_class"]) for row in object_list(inventory["profiles"])}, required_classes)
        self.assertFalse(selection_policy["winner_selected"])
        self.assertTrue(selection_policy["requires_local_heldout_evaluation"])
        for key in required:
            profile = object_value(profiles[key])
            self.assertGreaterEqual(set(profile), required_fields)
            self.assertIn("runtime", profile)
            self.assertIn("cpu_support", profile)
            self.assertIn("gpu_support", profile)
            self.assertIn("allowed_usage", profile)
            self.assertIn("fail_closed_behavior", profile)
            self.assertEqual(profile["status"], "unavailable")
            self.assertEqual(profile["claim_strength_contribution"], "none_until_validated")
            self.assertFalse(profile["score_contribution_allowed"])
            self.assertFalse(profile["readiness_contribution_allowed"])
            self.assertEqual(profile["claim_ceiling"], "unsupported")
            self.assertEqual(profile["failure_mode"], "unavailable")
            threshold_profile = object_value(profile["threshold_profile"])
            heldout = object_value(profile["local_heldout_metrics"])
            self.assertFalse(threshold_profile["claimable"])
            self.assertEqual(heldout["status"], "missing")
            self.assertFalse(heldout["claimable"])

    def test_models_status_cli_writes_wave3_profile_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "model-profiles.json"
            completed = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "models", "--status", "--json-out", str(output)],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            payload = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(payload["version"], "deepfake-lens-model-profile-inventory-v1")
        self.assertGreaterEqual(len(object_list(payload["profiles"])), 16)
        self.assertEqual(object_value(payload["summary"])["score_contribution_allowed_count"], 0)

    def test_wave3_profile_inventory_writes_model_card_templates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "inventory.json"
            payload = write_model_profile_inventory(output)
            self.assertTrue(output.exists())

        profile = object_value(object_list(payload["profiles"])[0])
        card = object_value(profile["model_card_template"])
        self.assertIn("training_data", card)
        self.assertIn("evaluation_data", card)
        self.assertIn("known_limitations", card)
        self.assertIn("local_heldout_metrics_required", card)

    def test_task8_profile_pack_stack_check_reports_missing_and_skipped_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "profiles"
            stack_path = root / "model-stack.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "models",
                    "--profile-pack-dir",
                    str(profile_dir),
                    "--stack-out",
                    str(stack_path),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            stack_payload = object_value(json.loads(stack_path.read_text(encoding="utf-8")))
            check_payload = validate_model_stack_profile(stack_path)

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(stack_payload["type"], "deepfake-lens-model-stack-v1")
        self.assertEqual(stack_payload["claim_ceiling"], "unsupported")
        self.assertIn("asset_inventory_schema", stack_payload)
        self.assertIn("component_coverage", stack_payload)
        self.assertIn("fail_closed_checks", stack_payload)
        self.assertIn("hedge_multi_branch", str(stack_payload["name"]).lower())
        components = object_list(stack_payload["components"])
        self.assertGreaterEqual(len(components), 4)
        self.assertTrue(any(object_value(component)["runtime"] == "onnx" for component in components))
        self.assertTrue(any("huggingface" in str(object_value(component)["runtime"]) for component in components))
        self.assertTrue(any(object_value(component)["runtime"] == "external-command" for component in components))
        self.assertFalse(bool(stack_payload["score_contribution_allowed"]))

        self.assertFalse(check_payload["available"])
        self.assertEqual(check_payload["failure_code"], "no_available_components")
        self.assertEqual(check_payload["claim_ceiling"], "unsupported")
        component_rows = object_list(check_payload["components"])
        statuses = {str(object_value(component)["status"]) for component in component_rows}
        self.assertIn("missing", statuses)
        self.assertIn("skipped", statuses)
        self.assertTrue(all(not bool(object_value(component)["executed"]) for component in component_rows))
        self.assertIn("components_missing", check_payload)
        self.assertIn("components_skipped", check_payload)

    def test_task8_models_cli_check_profile_exposes_stack_fail_closed_observable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "profiles"
            stack_path = root / "model-stack.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "models",
                    "--profile-pack-dir",
                    str(profile_dir),
                    "--stack-out",
                    str(stack_path),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )

            completed = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "models", "--check-profile", str(stack_path)],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            payload = object_value(json.loads(completed.stdout))
            profile_check = object_value(payload["profile_check"])

        self.assertEqual(completed.returncode, 0)
        self.assertIn("candidates", payload)
        self.assertFalse(profile_check["available"])
        self.assertEqual(profile_check["failure_code"], "no_available_components")
        self.assertEqual(profile_check["claim_ceiling"], "unsupported")
        self.assertTrue(all(not bool(object_value(component)["executed"]) for component in object_list(profile_check["components"])))
        self.assertFalse(payload["available"])
        self.assertEqual(payload["failure_code"], "no_available_components")
        self.assertEqual(payload["claim_ceiling"], "unsupported")
        self.assertIn("components_missing", payload)
        self.assertIn("components_skipped", payload)

    def test_task8_invalid_stack_profile_json_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = Path(tmp) / "broken-stack.json"
            profile_path.write_text("{not valid json", encoding="utf-8")

            payload = validate_model_stack_profile(profile_path)

        self.assertFalse(payload["available"])
        self.assertEqual(payload["failure_code"], "invalid_profile_json")
        self.assertEqual(payload["claim_ceiling"], "unsupported")
        self.assertEqual(payload["components"], [])
