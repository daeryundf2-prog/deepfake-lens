from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.cli import main as cli_main
from deepfake_lens.json_types import object_rows, object_value, string_list


class PublicBenchmarkFarmW13Tests(unittest.TestCase):
    def test_cli_writes_public_benchmark_farm_contract_and_failure_fix_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "public-benchmark-farm.json"
            failures = root / "public-failures-and-fixes.md"

            exit_code = cli_main(
                [
                    "public-benchmark-farm",
                    "--out",
                    str(out),
                    "--md-out",
                    str(failures),
                    "--max-attempts",
                    "100",
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))
            markdown = failures.read_text(encoding="utf-8")

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["schema_version"], "deepfake-lens-public-benchmark-farm-v2")
        for key in (
            "command_matrix",
            "per_dataset_matrix",
            "workflow_state_records",
            "source_artifacts",
            "existing_surfaces_reused",
            "datasets",
            "modality_summaries",
            "validation_matrix",
            "failure_records",
            "repair_records",
            "resource_caps",
            "overall_readiness_policy",
            "claim_caps",
            "limitations",
        ):
            self.assertIn(key, payload)
        self.assertGreaterEqual(len(object_rows(payload["command_matrix"])), 7)
        self.assertEqual(len(object_rows(payload["per_dataset_matrix"])), len(object_rows(payload["datasets"])))
        self.assertIn("dataset-fetch", string_list(payload["existing_surfaces_reused"]))
        self.assertEqual(len(object_rows(payload["validation_matrix"])), 0)
        required_caps = {
            "commercial_claim_allowed",
            "sample_only",
            "positive_only",
            "eval_only",
            "non_commercial",
            "gated_access",
            "unavailable",
            "license_unknown",
        }
        caps = {str(row["expected_cap"]) for row in object_rows(payload["claim_caps"])}
        self.assertGreaterEqual(caps, required_caps)
        states = {str(row["state"]) for row in object_rows(payload["workflow_state_records"])}
        self.assertGreaterEqual(states, {"attempt", "import", "validate", "benchmark", "failure", "repair", "retest"})
        resource_caps = object_value(payload["resource_caps"])
        self.assertEqual(resource_caps["max_attempts"], 100)
        self.assertEqual(resource_caps["retry_limit"], 1)
        self.assertIn("max_rows_per_dataset", resource_caps)
        self.assertIn("max_files_per_dataset", resource_caps)
        self.assertIn("max_runtime_seconds", resource_caps)
        self.assertIn("disk_cleanup_policy", resource_caps)
        self.assertIn("temp_roots", resource_caps)
        self.assertFalse(bool(payload["detector_uplift_claimed"]))
        self.assertNotIn(".omo", json.dumps(payload["source_artifacts"], ensure_ascii=False))
        policy = object_value(payload["overall_readiness_policy"])
        self.assertEqual(policy["required_modality_failure_policy"], "block_overall_readiness")
        self.assertFalse(bool(policy["average_away_required_modality_failures"]))
        for failure in object_rows(payload["failure_records"]):
            self.assertTrue(str(failure["follow_up_fix_task"]))
            self.assertTrue(str(failure["reproducible_command"]))
            self.assertTrue(str(failure["reproducible_step"]))
        limitations_text = "\n".join(string_list(payload["limitations"])).lower()
        self.assertIn("not a performance uplift", limitations_text)
        self.assertIn("does not improve detector accuracy", limitations_text)
        self.assertIn("fewer than 100", limitations_text)
        self.assertIn("follow_up_fix_task", markdown)
        self.assertIn("reproducible_command", markdown)
        self.assertIn("reproducible_step", markdown)
        self.assertIn("retested", markdown)

    def test_local_public_data_limits_validation_matrix_without_fake_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = root / "public-sample" / "test" / "1_fake" / "generator"
            sample.mkdir(parents=True)
            for index in range(3):
                _ = (sample / f"sample-{index}.txt").write_text("synthetic placeholder\n", encoding="utf-8")
            out = root / "farm.json"
            failures = root / "failures.md"

            exit_code = cli_main(
                [
                    "public-benchmark-farm",
                    "--evidence-root",
                    str(root),
                    "--local-data-root",
                    str(root / "public-sample"),
                    "--out",
                    str(out),
                    "--failures-md-out",
                    str(failures),
                    "--max-attempts",
                    "100",
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        self.assertEqual(exit_code, 0)
        rows = object_rows(payload["validation_matrix"])
        self.assertEqual(len(rows), 3)
        self.assertEqual({str(row["file_id"]) for row in rows}, {f"sample-{index}.txt" for index in range(3)})
        limitations = string_list(payload["limitations"])
        self.assertTrue(any("fewer than 100" in item for item in limitations))

    def test_bounded_replay_records_100_attempts_without_detector_uplift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = root / "public-sample"
            sample.mkdir()
            for index in range(125):
                _ = (sample / f"sample-{index:03}.png").write_bytes(b"synthetic placeholder\n")
            out = root / "farm.json"
            failures = root / "failures.md"

            exit_code = cli_main(
                [
                    "public-benchmark-farm",
                    "--evidence-root",
                    str(root),
                    "--local-data-root",
                    str(sample),
                    "--out",
                    str(out),
                    "--md-out",
                    str(failures),
                    "--max-attempts",
                    "100",
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        rows = object_rows(payload["validation_matrix"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(rows), 100)
        self.assertEqual({str(row["status"]) for row in rows}, {"attempted"})
        self.assertFalse(bool(payload["detector_uplift_claimed"]))
        self.assertIn("accounting-only", "\n".join(string_list(payload["limitations"])).lower())


if __name__ == "__main__":
    unittest.main()
