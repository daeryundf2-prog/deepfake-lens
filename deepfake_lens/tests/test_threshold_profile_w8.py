from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.claim_calibration import calibration_claim_gate_reasons
from deepfake_lens.json_types import float_value, object_value, string_list
from deepfake_lens.readiness_gates import build_modality_readiness
from deepfake_lens.threshold_profile_w8 import build_threshold_profile, write_w8_evidence


class ThresholdProfileW8Test(unittest.TestCase):
    def test_profile_from_separate_calibration_and_test_scores_records_w8_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "calibration-manifest.json"
            _ = manifest.write_text(json.dumps({"records": [{"path": "a.png", "split": "calibration"}]}), encoding="utf-8")

            profile = build_threshold_profile(
                version="w8-test-profile-v1",
                modality="image",
                claim_level="L3",
                threshold_source="calibration",
                target_fpr=0.10,
                target_recall=0.80,
                calibration_manifest_path=manifest,
                calibration_split_names=["calibration"],
                calibration_rows=_balanced_rows("calibration", high=92, low=15, pairs=12),
                test_split_names=["test"],
                test_rows=_balanced_rows("test", high=90, low=15, pairs=12),
                baseline_metrics={"recall": 0.75, "false_positive_rate": 0.20, "precision": 0.80},
            )

        fingerprint = object_value(profile.get("calibration_dataset_fingerprint"))
        split_policy = object_value(profile.get("split_policy"))
        intervals = object_value(profile.get("confidence_intervals"))
        sample_counts = object_value(profile.get("sample_counts"))
        abstention = object_value(profile.get("abstention_profile"))
        metric_delta = object_value(profile.get("metric_delta"))
        updated_metrics = object_value(profile.get("updated_metrics"))

        self.assertEqual(profile["version"], "w8-test-profile-v1")
        self.assertEqual(profile["modality"], "image")
        self.assertEqual(profile["claim_level"], "L3")
        self.assertIn("sha256", fingerprint)
        self.assertEqual(fingerprint["manifest_path"], str(manifest))
        self.assertEqual(fingerprint["split_names"], ["calibration"])
        self.assertEqual(fingerprint["row_counts"], {"calibration": 24})
        self.assertEqual(split_policy["status"], "separate_calibration")
        self.assertEqual(profile["source_split"], ["calibration"])
        self.assertEqual(profile["held_out_split"], ["test"])
        self.assertEqual(sample_counts["calibration"], {"positive": 12, "negative": 12, "total": 24})
        self.assertEqual(sample_counts["held_out"], {"positive": 12, "negative": 12, "total": 24})
        self.assertLessEqual(float_value(updated_metrics.get("false_positive_rate")), 0.10)
        self.assertGreaterEqual(float_value(updated_metrics.get("recall")), 0.80)
        self.assertIn("expected_calibration_error", updated_metrics)
        self.assertIn("brier_score", updated_metrics)
        self.assertIn("reliability_bins", updated_metrics)
        reliability_bins = updated_metrics.get("reliability_bins")
        if not isinstance(reliability_bins, list):
            raise AssertionError(f"expected reliability_bins list, got {type(reliability_bins).__name__}")
        self.assertGreater(len(reliability_bins), 0)
        for key in ("fpr", "fnr", "recall", "precision", "auroc", "ap", "eer", "ece", "brier"):
            self.assertIn(key, intervals)
        self.assertEqual(abstention["version"], "w8-abstention-profile-v1")
        self.assertIn("score_band", abstention)
        self.assertIn("abstain_rate", abstention)
        self.assertEqual(metric_delta["status"], "pass")
        self.assertTrue(profile["update_allowed"])

    def test_threshold_selection_on_final_or_test_splits_is_blocked(self) -> None:
        for split_name in ("test", "final", "hidden-final", "evaluation-only"):
            with self.subTest(split_name=split_name):
                profile = build_threshold_profile(
                    version="w8-test-profile-v1",
                    modality="video",
                    claim_level="L2",
                    threshold_source=split_name,
                    target_fpr=0.05,
                    target_recall=0.80,
                    calibration_manifest_path=None,
                    calibration_split_names=[split_name],
                    calibration_rows=_balanced_rows(split_name, high=88, low=12, pairs=12),
                    test_split_names=["test"],
                    test_rows=_balanced_rows("test", high=88, low=12, pairs=12),
                    baseline_metrics={"recall": 0.70, "false_positive_rate": 0.10},
                )

                split_policy = object_value(profile.get("split_policy"))
                self.assertEqual(profile["status"], "blocked")
                self.assertEqual(split_policy["status"], "blocked")
                self.assertIn("threshold_source_forbidden_split", string_list(split_policy.get("blockers")))
                self.assertFalse(profile["update_allowed"])

    def test_same_split_threshold_profile_cannot_be_promoted_as_held_out_proof(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.05,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["test"],
            calibration_rows=_balanced_rows("test", high=99, low=1, pairs=12),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=99, low=1, pairs=12),
            baseline_metrics={"recall": 0.70, "false_positive_rate": 0.20},
        )

        self.assertEqual(profile["status"], "blocked")
        self.assertEqual(profile["claim_gate_status"], "downgraded")
        self.assertIn("calibration_test_split_overlap", string_list(profile.get("blockers")))

    def test_hidden_final_rows_are_report_only_and_never_tune_thresholds(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.05,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["hidden-final"],
            calibration_rows=_balanced_rows("hidden-final", high=99, low=1, pairs=12),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=88, low=12, pairs=12),
            baseline_metrics={"recall": 0.70, "false_positive_rate": 0.20},
        )

        split_policy = object_value(profile.get("split_policy"))

        self.assertEqual(split_policy["status"], "blocked")
        self.assertEqual(split_policy["hidden_final_policy"], "report_only")
        self.assertIn("hidden_final_not_tunable", string_list(split_policy.get("blockers")))
        self.assertFalse(profile["update_allowed"])

    def test_hidden_final_row_labels_block_tuning_when_split_argument_is_stale(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.05,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["calibration"],
            calibration_rows=_balanced_rows("hidden-final", high=99, low=1, pairs=12),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=88, low=12, pairs=12),
            baseline_metrics={"recall": 0.70, "false_positive_rate": 0.20},
        )

        split_policy = object_value(profile.get("split_policy"))

        self.assertEqual(split_policy["status"], "blocked")
        self.assertEqual(split_policy["hidden_final_policy"], "report_only")
        self.assertIn("hidden_final_not_tunable", string_list(split_policy.get("blockers")))
        self.assertFalse(profile["update_allowed"])

    def test_evaluation_only_row_labels_block_tuning_when_split_argument_is_stale(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.05,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["calibration"],
            calibration_rows=_balanced_rows("evaluation-only", high=99, low=1, pairs=12),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=88, low=12, pairs=12),
            baseline_metrics={"recall": 0.70, "false_positive_rate": 0.20},
        )

        split_policy = object_value(profile.get("split_policy"))
        search = object_value(profile.get("threshold_search"))

        self.assertEqual(split_policy["status"], "blocked")
        self.assertIn("threshold_source_forbidden_split", string_list(split_policy.get("blockers")))
        self.assertEqual(search["status"], "blocked")
        self.assertFalse(profile["update_allowed"])

    def test_claim_gate_reads_profile_confidence_interval_lower_bound(self) -> None:
        reasons = calibration_claim_gate_reasons(
            {
                "calibration_claim": {},
                "expected_calibration_error": 0.01,
                "false_negative_rate": 0.05,
                "false_positive_rate": 0.02,
                "confidence_intervals": {"recall": {"lower": 0.10, "upper": 0.90}},
            }
        )

        self.assertIn("recall_lower_confidence_bound_below_0.80", reasons)

    def test_readiness_gate_downgrades_l3_when_metric_confidence_gates_miss(self) -> None:
        readiness = build_modality_readiness(
            {
                "rows": [
                    {
                        "samples": 240,
                        "positive_samples": 120,
                        "negative_samples": 120,
                        "auroc": 0.91,
                        "average_precision": 0.92,
                        "false_positive_rate": 0.02,
                        "false_negative_rate": 0.21,
                        "expected_calibration_error": 0.06,
                        "confidence_intervals": {"recall": {"lower": 0.62, "upper": 0.88}},
                    }
                ]
            },
            source_eval={},
            audio={},
            video={},
            release={},
            release_gate_blockers=[],
        )

        image = object_value(readiness.get("image"))

        self.assertNotEqual(image["status"], "L3")
        self.assertIn("false_negative_rate_above_0.20", string_list(image.get("blockers")))
        self.assertIn("expected_calibration_error_above_0.05", string_list(image.get("blockers")))
        self.assertIn("recall_lower_confidence_bound_below_0.80", string_list(image.get("blockers")))

    def test_threshold_update_without_baseline_metric_delta_is_blocked(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="audio",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.10,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["calibration"],
            calibration_rows=_balanced_rows("calibration", high=91, low=11, pairs=12),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=89, low=13, pairs=12),
            baseline_metrics=None,
        )

        metric_delta = object_value(profile.get("metric_delta"))
        self.assertEqual(metric_delta["status"], "fail")
        self.assertIn("missing_baseline_metrics", string_list(metric_delta.get("blockers")))
        self.assertFalse(profile["update_allowed"])

    def test_insufficient_samples_record_ci_blockers_and_conservative_update_status(self) -> None:
        profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.10,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["calibration"],
            calibration_rows=_balanced_rows("calibration", high=91, low=11, pairs=2),
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=89, low=13, pairs=2),
            baseline_metrics={"recall": 0.40, "false_positive_rate": 0.50},
        )

        intervals = object_value(profile.get("confidence_intervals"))
        self.assertEqual(intervals["status"], "insufficient_samples")
        self.assertIn("insufficient_ci_samples", string_list(intervals.get("blockers")))
        for key in ("fpr", "fnr", "recall", "precision", "auroc", "ap", "eer", "ece", "brier"):
            metric_interval = object_value(intervals.get(key))
            self.assertEqual(metric_interval["status"], "insufficient_samples")
            self.assertEqual(metric_interval["available"], False)
            self.assertIn("insufficient_ci_samples", string_list(metric_interval.get("blockers")))
        self.assertFalse(profile["update_allowed"])

    def test_malformed_rows_or_missing_metrics_fail_closed(self) -> None:
        malformed_profile = build_threshold_profile(
            version="w8-test-profile-v1",
            modality="image",
            claim_level="L3",
            threshold_source="calibration",
            target_fpr=0.10,
            target_recall=0.80,
            calibration_manifest_path=None,
            calibration_split_names=["calibration"],
            calibration_rows=[{"score": 90, "split": "calibration"}],
            test_split_names=["test"],
            test_rows=_balanced_rows("test", high=89, low=13, pairs=12),
            baseline_metrics={"recall": 0.40},
        )

        self.assertFalse(malformed_profile["update_allowed"])
        self.assertIn("malformed_calibration_rows", string_list(malformed_profile.get("blockers")))
        metric_delta = object_value(malformed_profile.get("metric_delta"))
        self.assertIn("missing_baseline_metric:false_positive_rate", string_list(metric_delta.get("blockers")))

    def test_write_w8_evidence_writes_canonical_profile_and_delta_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp)
            profile = build_threshold_profile(
                version="w8-test-profile-v1",
                modality="image",
                claim_level="L3",
                threshold_source="calibration",
                target_fpr=0.10,
                target_recall=0.80,
                calibration_manifest_path=None,
                calibration_split_names=["calibration"],
                calibration_rows=_balanced_rows("calibration", high=91, low=11, pairs=12),
                test_split_names=["test"],
                test_rows=_balanced_rows("test", high=89, low=13, pairs=12),
                baseline_metrics={"recall": 0.50, "false_positive_rate": 0.30},
            )

            paths = write_w8_evidence(output_root, profile)

            profile_payload = object_value(json.loads(paths["threshold_profile"].read_text(encoding="utf-8")))
            delta_payload = object_value(json.loads(paths["metric_delta"].read_text(encoding="utf-8")))

        self.assertEqual(profile_payload["version"], "w8-test-profile-v1")
        self.assertIn("calibration_dataset_fingerprint", profile_payload)
        self.assertEqual(delta_payload, object_value(profile_payload.get("metric_delta")))


def _balanced_rows(split: str, *, high: int, low: int, pairs: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index in range(pairs):
        rows.append({"score": high - (index % 3), "label": True, "split": split, "artifact_hash": f"{split}-ai-{index}"})
        rows.append({"score": low + (index % 3), "label": False, "split": split, "artifact_hash": f"{split}-real-{index}"})
    return rows
