from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.cli import main as cli_main
from deepfake_lens.evaluation_farm import build_evaluation_farm_report
from deepfake_lens.json_types import float_value, object_list, object_value, string_list
from deepfake_lens.tests.evaluation_farm_fixtures import benchmark_payload, config_payload, int_value, lodo_config_payload, write_config, write_manifest


class EvaluationFarmWave14Tests(unittest.TestCase):
    def test_eval_farm_cli_writes_cache_manifest_and_fresh_manual_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            config = write_config(root, manifest, claimed_modalities=["image"])
            out = root / "farm.json"
            md_out = root / "farm.md"
            cache_out = root / "cache.json"

            exit_code = cli_main(
                [
                    "eval-farm",
                    "--config",
                    str(config),
                    "--json-out",
                    str(out),
                    "--md-out",
                    str(md_out),
                    "--cache-out",
                    str(cache_out),
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))
            cache = json.loads(cache_out.read_text(encoding="utf-8"))
            markdown = md_out.read_text(encoding="utf-8")

        image_coverage = object_value(object_value(payload["coverage"])["image"])
        eval_pack = next(pack for pack in object_list(cache["packs"]) if object_value(pack)["role"] == "evaluation-only")
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["mode"], "manual")
        self.assertEqual(payload["freshness_gate"], "fresh")
        self.assertEqual(image_coverage["status"], "pass")
        self.assertGreaterEqual(int_value(image_coverage["trainable_packs"]), 1)
        self.assertGreaterEqual(int_value(image_coverage["heldout_packs"]), 1)
        self.assertFalse(bool(object_value(eval_pack)["train_allowed"]))
        self.assertTrue(str(object_value(eval_pack)["manifest_sha256"]))
        self.assertTrue(any("AI-GenBench" in note for note in string_list(payload["watchlist_notes"])))
        self.assertIn("readiness consumes only fresh benchmark artifacts", markdown)

    def test_eval_farm_blocks_claimed_modality_without_trainable_and_heldout_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            config = config_payload(root, manifest, claimed_modalities=["image", "audio"])

            payload = build_evaluation_farm_report(config)

        audio_coverage = object_value(object_value(payload["coverage"])["audio"])
        self.assertEqual(audio_coverage["status"], "blocked")
        self.assertIn("missing_trainable_pack", string_list(audio_coverage["blockers"]))
        self.assertIn("missing_heldout_pack", string_list(audio_coverage["blockers"]))
        self.assertEqual(payload["status"], "blocked")

    def test_eval_farm_trend_gate_fails_when_metrics_decline_beyond_tolerance(self) -> None:
        current: dict[str, object] = {
            "version": "evaluation-farm-report-v1",
            "benchmarks": [{"modality": "image", "rows": [{"name": "off", "auroc": 0.80, "recall": 0.70}]}],
        }
        previous: dict[str, object] = {
            "version": "evaluation-farm-report-v1",
            "benchmarks": [{"modality": "image", "rows": [{"name": "off", "auroc": 0.90, "recall": 0.90}]}],
        }

        payload = build_evaluation_farm_report(config_payload(Path("."), Path("manifest.json")), current_benchmarks=current, previous_report=previous, tolerance=0.05)

        trend = object_value(payload["trend_gate"])
        self.assertEqual(trend["status"], "fail")
        self.assertIn("image:off:auroc", string_list(trend["declines"]))
        self.assertIn("image:off:recall", string_list(trend["declines"]))

    def test_leave_one_dataset_out_report_blocks_aggregate_overclaim(self) -> None:
        config = lodo_config_payload(Path("."), Path("manifest.json"))
        current: dict[str, object] = {
            "benchmarks": [
                benchmark_payload("AIGC", recall=0.62, false_positive_rate=0.04, auroc=0.76, average_precision=0.78),
                benchmark_payload("Defactify", recall=0.58, false_positive_rate=0.03, auroc=0.80, average_precision=0.81),
                benchmark_payload("ForgeSpectrum", recall=0.10, false_positive_rate=0.00, auroc=0.56, average_precision=0.52),
                benchmark_payload("Project1", recall=0.12, false_positive_rate=0.02, auroc=0.55, average_precision=0.54),
                benchmark_payload("X-AIGD", recall=0.44, false_positive_rate=None, auroc=None, average_precision=0.44, negatives=0),
                benchmark_payload("hard-example-regression", recall=0.51, false_positive_rate=0.05, auroc=0.71, average_precision=0.72),
            ]
        }

        payload = build_evaluation_farm_report(config, current_benchmarks=current)

        lodo = object_value(payload["leave_one_dataset_out"])
        rows = [object_value(row) for row in object_list(lodo["rows"])]
        aggregate = object_value(lodo["aggregate"])
        row_by_id = {str(row["scenario_id"]): row for row in rows}
        self.assertEqual(lodo["aggregate_status"], "blocked_when_any_required_lane_fails")
        self.assertFalse(bool(aggregate["claimable"]))
        self.assertIn("mixed_source_to_forgespectrum:recall_below_required_minimum", string_list(aggregate["blockers"]))
        self.assertIn("mixed_source_to_project1:recall_below_required_minimum", string_list(aggregate["blockers"]))
        self.assertEqual(
            set(row_by_id),
            {
                "defactify_to_aigc",
                "aigc_to_defactify",
                "mixed_source_to_forgespectrum",
                "mixed_source_to_project1",
                "xaigd_positive_recall_only",
                "hard_example_regression",
            },
        )
        for row in rows:
            self.assertIn("recall", row)
            self.assertIn("false_positive_rate", row)
            self.assertIn("auroc", row)
            self.assertIn("average_precision", row)
            self.assertIn("confidence_intervals", row)
            self.assertEqual(row["split_policy"], "train_or_calibration_sources_excluded_from_heldout")
        xaigd = row_by_id["xaigd_positive_recall_only"]
        self.assertFalse(bool(xaigd["binary_claim_allowed"]))
        self.assertEqual(xaigd["claim_status"], "recall_only")
        self.assertIn("missing_negative_samples", string_list(xaigd["blockers"]))


    def test_evaluation_farm_blocks_required_dataset_regression(self) -> None:
        config = lodo_config_payload(Path("."), Path("manifest.json"))
        config["required_public_benchmarks"] = _required_public_benchmarks()
        previous: dict[str, object] = {
            "benchmarks": [
                _benchmark_with_artifact("AIGC", recall=0.50, false_positive_rate=0.03, auroc=0.80, average_precision=0.82),
                _benchmark_with_artifact("Defactify", recall=0.70, false_positive_rate=0.04, auroc=0.86, average_precision=0.88),
                _benchmark_with_artifact("ForgeSpectrum", recall=0.55, false_positive_rate=0.04, auroc=0.78, average_precision=0.79),
                _benchmark_with_artifact("Project1", recall=0.52, false_positive_rate=0.05, auroc=0.76, average_precision=0.77),
                _benchmark_with_artifact("X-AIGD", recall=0.48, false_positive_rate=None, auroc=None, average_precision=0.48, negatives=0),
                _benchmark_with_artifact("AVGen", recall=0.60, false_positive_rate=0.04, auroc=0.83, average_precision=0.84, modality="video"),
                _benchmark_with_artifact("ASVspoof", recall=0.64, false_positive_rate=0.03, auroc=0.84, average_precision=0.85, equal_error_rate=0.14, modality="audio"),
            ]
        }
        current: dict[str, object] = {
            "benchmarks": [
                _benchmark_with_artifact("AIGC", recall=0.10, false_positive_rate=0.02, auroc=0.87, average_precision=0.89, artifact_suffix="current"),
                _benchmark_with_artifact("Defactify", recall=0.72, false_positive_rate=0.03, auroc=0.88, average_precision=0.89, artifact_suffix="current"),
                _benchmark_with_artifact("ForgeSpectrum", recall=0.56, false_positive_rate=0.03, auroc=0.79, average_precision=0.80, artifact_suffix="current"),
                _benchmark_with_artifact("Project1", recall=0.53, false_positive_rate=0.04, auroc=0.77, average_precision=0.78, artifact_suffix="current"),
                _benchmark_with_artifact("X-AIGD", recall=0.49, false_positive_rate=None, auroc=None, average_precision=0.49, negatives=0, artifact_suffix="current"),
                _benchmark_with_artifact("AVGen", recall=0.61, false_positive_rate=0.03, auroc=0.84, average_precision=0.85, modality="video"),
                _benchmark_with_artifact("ASVspoof", recall=0.66, false_positive_rate=0.03, auroc=0.85, average_precision=0.86, equal_error_rate=0.22, modality="audio", artifact_suffix="current"),
            ]
        }

        payload = build_evaluation_farm_report(config, current_benchmarks=current, previous_report=previous, tolerance=0.05)

        trend = object_value(payload["trend_gate"])
        rows = [object_value(row) for row in object_list(trend["rows"])]
        row_by_dataset = {str(row["dataset"]): row for row in rows}
        aigc_metrics = object_value(row_by_dataset["AIGC"]["metrics"])
        asvspoof_metrics = object_value(row_by_dataset["ASVspoof"]["metrics"])
        self.assertEqual(payload["status"], "blocked")
        self.assertEqual(trend["status"], "fail")
        self.assertFalse(bool(trend["readiness_uplift_allowed"]))
        self.assertIn("image:AIGC:recall", string_list(trend["declines"]))
        self.assertIn("image:AIGC:recall_regressed", string_list(trend["blockers"]))
        self.assertIn("video:AVGen:stale_required_artifact", string_list(trend["blockers"]))
        self.assertIn("audio:ASVspoof:equal_error_rate", string_list(trend["declines"]))
        for metric in ["recall", "false_positive_rate", "auroc", "average_precision", "equal_error_rate", "samples"]:
            self.assertIn("delta", object_value(aigc_metrics[metric]))
        self.assertGreater(float_value(object_value(asvspoof_metrics["equal_error_rate"])["delta"]), 0.0)

    def test_evaluation_farm_blocks_missing_required_public_artifact(self) -> None:
        config = lodo_config_payload(Path("."), Path("manifest.json"))
        config["required_public_benchmarks"] = _required_public_benchmarks()
        current: dict[str, object] = {
            "benchmarks": [
                _benchmark_with_artifact("Defactify", recall=0.72, false_positive_rate=0.03, auroc=0.88, average_precision=0.89, artifact_suffix="current"),
                _benchmark_with_artifact("ForgeSpectrum", recall=0.56, false_positive_rate=0.03, auroc=0.79, average_precision=0.80, artifact_suffix="current"),
                _benchmark_with_artifact("Project1", recall=0.53, false_positive_rate=0.04, auroc=0.77, average_precision=0.78, artifact_suffix="current"),
                _benchmark_with_artifact("X-AIGD", recall=0.49, false_positive_rate=None, auroc=None, average_precision=0.49, negatives=0, artifact_suffix="current"),
                _benchmark_with_artifact("AVGen", recall=0.61, false_positive_rate=0.03, auroc=0.84, average_precision=0.85, modality="video", artifact_suffix="current"),
            ]
        }

        payload = build_evaluation_farm_report(config, current_benchmarks=current)

        trend = object_value(payload["trend_gate"])
        self.assertEqual(payload["status"], "blocked")
        self.assertEqual(trend["status"], "blocked_missing_required_artifact")
        self.assertFalse(bool(trend["readiness_uplift_allowed"]))
        self.assertIn("image:AIGC:missing_required_artifact", string_list(trend["blockers"]))

    def test_trend_gate_separates_accounting_change_from_performance_change(self) -> None:
        config = lodo_config_payload(Path("."), Path("manifest.json"))
        config["required_public_benchmarks"] = [{"dataset": "AIGC", "modality": "image", "required": True}]
        previous: dict[str, object] = {
            "benchmarks": [
                _benchmark_with_artifact("AIGC", recall=0.80, false_positive_rate=0.04, auroc=0.91, average_precision=0.92)
            ]
        }
        current: dict[str, object] = {
            "benchmarks": [
                _benchmark_with_artifact(
                    "AIGC",
                    recall=0.80,
                    false_positive_rate=0.04,
                    auroc=0.91,
                    average_precision=0.92,
                    artifact_suffix="current",
                    negatives=120,
                )
            ]
        }

        payload = build_evaluation_farm_report(config, current_benchmarks=current, previous_report=previous, tolerance=0.05)

        trend = object_value(payload["trend_gate"])
        row = object_value(object_list(trend["rows"])[0])
        classification = object_value(row["change_classification"])
        self.assertEqual(trend["status"], "pass")
        self.assertEqual(string_list(row["declines"]), [])
        self.assertEqual(string_list(classification["performance_changes"]), [])
        self.assertIn("image:AIGC:samples", string_list(classification["accounting_changes"]))
        self.assertIn("image:AIGC:samples", string_list(trend["accounting_changes"]))
        self.assertFalse(bool(trend["detector_uplift_claimed"]))


def _required_public_benchmarks() -> list[dict[str, object]]:
    return [
        {"dataset": "AIGC", "modality": "image", "required": True},
        {"dataset": "Defactify", "modality": "image", "required": True},
        {"dataset": "ForgeSpectrum", "modality": "image", "required": True},
        {"dataset": "Project1", "modality": "image", "required": True},
        {"dataset": "X-AIGD", "modality": "image", "required": True, "recall_only": True},
        {"dataset": "AVGen", "modality": "video", "required": True},
        {"dataset": "ASVspoof", "modality": "audio", "when_available": True},
    ]


def _benchmark_with_artifact(
    pack_name: str,
    *,
    recall: float,
    false_positive_rate: float | None,
    auroc: float | None,
    average_precision: float | None,
    negatives: int = 20,
    modality: str = "image",
    equal_error_rate: float | None = None,
    artifact_suffix: str = "previous",
) -> dict[str, object]:
    payload = benchmark_payload(
        pack_name,
        recall=recall,
        false_positive_rate=false_positive_rate,
        auroc=auroc,
        average_precision=average_precision,
        negatives=negatives,
        modality=modality,
        equal_error_rate=equal_error_rate,
    )
    payload["artifact_id"] = f"{pack_name}:{artifact_suffix}"
    payload["generated_at"] = "2026-06-05T00:00:00+00:00" if artifact_suffix == "current" else "2026-06-04T00:00:00+00:00"
    return payload


if __name__ == "__main__":
    unittest.main()
