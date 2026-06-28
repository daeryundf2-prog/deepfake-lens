from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import cast

from deepfake_lens import dataset_connectors
from deepfake_lens.dataset_sources import list_dataset_sources, write_dataset_sources_markdown
from deepfake_lens.public_data import _safe_path_part


JsonDict = dict[str, object]


def _rows(payload: JsonDict, key: str) -> list[JsonDict]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} is not a list")
    rows: list[JsonDict] = []
    for item in value:
        if not isinstance(item, dict):
            raise AssertionError(f"{key} contains a non-object row")
        rows.append(cast(JsonDict, item))
    return rows


def _dict(payload: JsonDict, key: str) -> JsonDict:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} is not an object")
    return cast(JsonDict, value)


def _string_list(payload: JsonDict, key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} is not a list")
    return [str(item) for item in value]


class DatasetConnectorTests(unittest.TestCase):
    def test_dataset_matrix_marks_claim_role_and_license_gate(self) -> None:
        catalog = list_dataset_sources()
        by_key = {str(row["key"]): row for row in _rows(catalog, "sources")}

        for key in ("aigc-detection-benchmark", "defactify-ms-cocoai", "forgespectrum-114k", "x-aigd"):
            self.assertIn(key, by_key)

        required_fields = {
            "access_mode",
            "claim_role",
            "commercial_use_status",
            "checksum_plan",
            "citation_url",
            "download_cap",
            "install_mode",
            "local_path",
            "local_status",
            "requires_terms_review",
            "redistribution",
            "source_url",
            "split_leakage_status",
            "split_role",
            "full_mirror_allowed",
        }
        allowed_roles = {
            "train",
            "calibration",
            "heldout",
            "regression",
            "source-attribution",
            "video",
            "audio",
            "provenance",
            "watchlist",
        }
        for row in _rows(catalog, "sources"):
            missing = required_fields.difference(row)
            self.assertEqual(set(), missing, str(row.get("key")))
            self.assertIn(row["claim_role"], allowed_roles, str(row.get("key")))
            self.assertIsInstance(row["requires_terms_review"], bool, str(row.get("key")))
            self.assertIsInstance(row["full_mirror_allowed"], bool, str(row.get("key")))
            self.assertNotEqual("", row["download_cap"], str(row.get("key")))
            self.assertNotEqual("", row["checksum_plan"], str(row.get("key")))
            self.assertNotEqual("", row["install_mode"], str(row.get("key")))
            self.assertNotEqual("", row["redistribution"], str(row.get("key")))
            self.assertNotEqual("", row["citation_url"], str(row.get("key")))
            self.assertNotEqual("", row["source_url"], str(row.get("key")))
            self.assertIn(row["split_role"], {"train", "calibration", "held-out", "hard-regression", "hidden-final", "evaluation-only", "watchlist"})
            self.assertIn(row["split_leakage_status"], {"not-evaluated-local-absent", "requires-manifest-validation", "watchlist-only"})
            self.assertIn(row["local_status"], {"operator-provided-path", "absent"})
            if row["local_status"] == "absent":
                self.assertNotEqual("", row["absence_reason"], str(row.get("key")))

        for key in ("genvidbench", "fakeparts"):
            row = by_key[key]
            self.assertFalse(row["full_mirror_allowed"])
            self.assertEqual(row["download_cap"], "bounded_subset_only")

    def test_positive_only_sources_block_binary_threshold_calibration_in_matrix_and_docs(self) -> None:
        catalog = list_dataset_sources()
        by_key = {str(row["key"]): row for row in _rows(catalog, "sources")}

        for key in ("x-aigd", "avgen-bench", "mlaad", "wavefake"):
            row = by_key[key]
            calibration_block = _dict(row, "binary_threshold_calibration")
            self.assertEqual(row["label_balance"], "positive-only", key)
            self.assertFalse(row["binary_threshold_calibration_allowed"], key)
            self.assertFalse(calibration_block["allowed"], key)
            self.assertEqual(calibration_block["status"], "blocked_positive_only", key)
            self.assertEqual(row["claim_cap"], "positive-recall-or-source-attribution-only", key)
            self.assertIn("missing_negative_reference", _string_list(calibration_block, "blockers"), key)

        self.assertTrue(by_key["aigc-detection-benchmark"]["binary_threshold_calibration_allowed"])
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "dataset-sources.md"
            write_dataset_sources_markdown(md_path, query="X-AIGD")
            markdown = md_path.read_text(encoding="utf-8")

        self.assertIn("Label balance: `positive-only`", markdown)
        self.assertIn("Binary threshold calibration: `blocked_positive_only`", markdown)
        self.assertIn("Claim cap: `positive-recall-or-source-attribution-only`", markdown)

    def test_wave2_plan_anchor_sources_are_cataloged_and_training_gated(self) -> None:
        status = dataset_connectors.build_dataset_connector_status()
        by_key = {str(row["key"]): row for row in _rows(status, "connectors")}

        expected = {
            "openfake",
            "hemg",
            "kubasad",
            "avgen-bench",
            "genvidbench",
            "c2pa-public-test-files",
            "mnw-witness",
        }
        self.assertGreaterEqual(set(by_key), expected)
        self.assertEqual(by_key["openfake"]["availability_status"], "manual-gated")
        self.assertIn("image", _string_list(by_key["openfake"], "modalities"))
        self.assertIn("image", _string_list(by_key["hemg"], "modalities"))
        self.assertIn("image", _string_list(by_key["kubasad"], "modalities"))
        self.assertEqual(by_key["avgen-bench"]["availability_status"], "manual-gated")
        self.assertEqual(by_key["genvidbench"]["availability_status"], "manual-gated")
        for key in ("openfake", "hemg", "kubasad", "avgen-bench", "genvidbench"):
            row = by_key[key]
            if row["usage_status"] != "training-after-gates":
                self.assertFalse(row["training_allowed"], key)
                self.assertFalse(row["calibration_allowed"], key)

        c2pa = by_key["c2pa-public-test-files"]
        self.assertEqual(c2pa["usage_status"], "evaluation-only")
        self.assertEqual(c2pa["split_role"], "held-out")
        self.assertFalse(c2pa["training_allowed"])
        self.assertFalse(c2pa["calibration_allowed"])

    def test_wave2_required_sources_have_status_and_policy_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            status = dataset_connectors.build_dataset_connector_status(data_root=root / "data")
            by_key = {str(row["key"]): row for row in _rows(status, "connectors")}

            self.assertEqual(status["version"], "deepfake-lens-dataset-connector-status-v1")
            self.assertGreaterEqual(set(by_key), set(dataset_connectors.REQUIRED_CONNECTOR_KEYS))
            self.assertEqual(by_key["genimage"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["ai-genbench"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["cnn-detection-forensynths"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["dire"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["deepfakebench"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["genvidbench"]["availability_status"], "manual-gated")

            witness = by_key["mnw-witness"]
            self.assertEqual(witness["usage_status"], "evaluation-only")
            self.assertEqual(witness["split_role"], "hidden-final")
            self.assertEqual(witness["redistribution"], "not_allowed")
            self.assertEqual(witness["commercial_use"], "not_allowed")
            self.assertFalse(witness["training_allowed"])
            self.assertFalse(witness["calibration_allowed"])
            self.assertTrue(witness["hidden_final_rejected_for_training"])

    def test_status_supports_partial_local_availability_without_breaking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_genimage = root / "data" / "genimage"
            local_genimage.mkdir(parents=True)
            (local_genimage / "placeholder.txt").write_text("operator-provided marker\n", encoding="utf-8")

            status = dataset_connectors.build_dataset_connector_status(data_root=root / "data")
            by_key = {str(row["key"]): row for row in _rows(status, "connectors")}

            self.assertEqual(by_key["genimage"]["availability_status"], "available-locally")
            self.assertEqual(by_key["dfdc"]["availability_status"], "manual-gated")
            self.assertEqual(by_key["dfdc"]["evidence_strength_effect"], "missing-source-reduces-strength")
            availability_counts = _dict(_dict(status, "summary"), "availability_status_counts")
            self.assertIn("manual-gated", availability_counts)

    def test_connector_dry_runs_never_download_or_train_gated_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in dataset_connectors.REQUIRED_CONNECTOR_KEYS:
                plan = dataset_connectors.build_dataset_connector_dry_run(key, out_root=root / key)
                self.assertEqual(plan["source_key"], key)
                self.assertTrue(plan["dry_run"])
                self.assertEqual(plan["network_writes"], "disabled")
                self.assertEqual(plan["downloads_started"], 0)
                self.assertIn("operator_terms_required", _string_list(plan, "manual_gates"))
                if plan["split_role"] == "hidden-final":
                    self.assertFalse(plan["training_allowed"])
                    self.assertFalse(plan["calibration_allowed"])

    def test_public_data_path_part_sanitizer_blocks_adversarial_metadata_names(self) -> None:
        adversarial_values = [
            "../escape",
            "/tmp/absolute",
            "model\nContent-Disposition: attachment",
            "provider<script>alert(1)</script>",
            "..",
        ]

        sanitized = [_safe_path_part(value) for value in adversarial_values]

        self.assertEqual(sanitized[-1], "unknown-generator")
        for value in sanitized:
            self.assertNotIn("/", value)
            self.assertNotIn("\\", value)
            self.assertNotIn("\n", value)
            self.assertNotIn("<", value)
            self.assertNotIn(">", value)
            self.assertNotIn("..", value)
            self.assertNotEqual("", value)

    def test_smoke_fixtures_mimic_manifest_shapes_without_media(self) -> None:
        smoke = dataset_connectors.build_dataset_connector_smoke_fixtures()
        self.assertEqual(smoke["version"], "deepfake-lens-dataset-connector-smoke-fixtures-v1")
        fixture_policy = _dict(smoke, "fixture_policy")
        self.assertFalse(fixture_policy["redistributes_restricted_media"])
        self.assertTrue(fixture_policy["records_are_placeholders"])

        shapes = {str(row["shape"]): row for row in _rows(smoke, "fixtures")}
        self.assertGreaterEqual(set(shapes), {"image", "video", "audio", "evaluation-only"})
        for row in _rows(smoke, "fixtures"):
            for record in _rows(row, "records"):
                self.assertTrue(str(record["path"]).endswith(".placeholder"))
                self.assertEqual(record["license"], "placeholder-no-media")
                self.assertNotIn("raw_media_bytes", record)

    def test_status_module_writes_json_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            status_path = root / "status.json"
            smoke_path = root / "smoke.json"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens.dataset_connectors",
                    "--data-root",
                    str(root / "data"),
                    "--status-out",
                    str(status_path),
                    "--smoke-out",
                    str(smoke_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(status_path.read_text(encoding="utf-8"))["version"], "deepfake-lens-dataset-connector-status-v1")
            self.assertEqual(json.loads(smoke_path.read_text(encoding="utf-8"))["version"], "deepfake-lens-dataset-connector-smoke-fixtures-v1")

    def test_plan_named_dataset_sources_cli_alias_writes_catalog_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            json_path = root / "dataset-catalog.json"
            md_path = root / "dataset-catalog.md"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "dataset-sources",
                    "--json-out",
                    str(json_path),
                    "--md-out",
                    str(md_path),
                    "--format",
                    "json",
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            catalog = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(catalog["version"], "deepfake-lens-dataset-sources-v1")
            self.assertIn("OpenFake", md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
