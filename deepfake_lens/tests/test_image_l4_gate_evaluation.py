from __future__ import annotations

import unittest

from deepfake_lens.evaluate import evaluate_image_detector_l4_gate


class EvaluateImageDetectorL4GateTest(unittest.TestCase):
    def test_l4_gate_passes_with_sufficient_samples_and_metrics(self) -> None:
        evaluation = {
            "positive_count": 600,
            "negative_count": 600,
            "metrics": {
                "auroc": 0.95,
                "average_precision": 0.93,
                "false_positive_rate": 0.03,
                "false_negative_rate": 0.10,
                "expected_calibration_error": 0.03,
            },
        }
        gate = evaluate_image_detector_l4_gate(evaluation, candidate_key="test-detector")
        self.assertEqual(gate["l4_status"], "eligible_for_review")
        self.assertEqual(gate["l3_status"], "eligible_for_review")
        self.assertEqual(gate["claim_level"], "l4-evidence-present-review-required")
        self.assertEqual(gate["candidate_key"], "test-detector")
        self.assertEqual(len(gate["l4_blockers"]), 0)

    def test_l4_gate_blocked_by_insufficient_samples(self) -> None:
        evaluation = {
            "positive_count": 100,
            "negative_count": 100,
            "metrics": {
                "auroc": 0.95,
                "average_precision": 0.93,
                "false_positive_rate": 0.03,
                "false_negative_rate": 0.10,
                "expected_calibration_error": 0.03,
            },
        }
        gate = evaluate_image_detector_l4_gate(evaluation)
        self.assertEqual(gate["l4_status"], "blocked")
        self.assertIn("heldout_positive_count_below_500", gate["l4_blockers"])
        self.assertIn("heldout_negative_count_below_500", gate["l4_blockers"])
        self.assertEqual(gate["claim_level"], "l3-evidence-present-review-required")

    def test_l4_gate_blocked_by_low_auroc(self) -> None:
        evaluation = {
            "positive_count": 600,
            "negative_count": 600,
            "metrics": {
                "auroc": 0.85,
                "average_precision": 0.93,
                "false_positive_rate": 0.03,
                "false_negative_rate": 0.10,
                "expected_calibration_error": 0.03,
            },
        }
        gate = evaluate_image_detector_l4_gate(evaluation)
        self.assertEqual(gate["l4_status"], "blocked")
        self.assertIn("auroc_below_0_90", gate["l4_blockers"])

    def test_l4_gate_blocked_by_high_fpr(self) -> None:
        evaluation = {
            "positive_count": 600,
            "negative_count": 600,
            "metrics": {
                "auroc": 0.95,
                "average_precision": 0.93,
                "false_positive_rate": 0.08,
                "false_negative_rate": 0.10,
                "expected_calibration_error": 0.03,
            },
        }
        gate = evaluate_image_detector_l4_gate(evaluation)
        self.assertEqual(gate["l4_status"], "blocked")
        self.assertIn("false_positive_rate_above_0_05", gate["l4_blockers"])

    def test_l4_gate_extracts_counts_from_confusion(self) -> None:
        evaluation = {
            "confusion": {
                "true_positive": 600,
                "false_negative": 50,
                "true_negative": 600,
                "false_positive": 30,
            },
            "metrics": {
                "auroc": 0.95,
                "average_precision": 0.93,
                "false_positive_rate": 0.03,
                "false_negative_rate": 0.08,
                "expected_calibration_error": 0.03,
            },
        }
        gate = evaluate_image_detector_l4_gate(evaluation)
        self.assertEqual(gate["positive_count"], 650)
        self.assertEqual(gate["negative_count"], 630)
        self.assertEqual(gate["l4_status"], "eligible_for_review")

    def test_l4_gate_missing_metrics_blocks(self) -> None:
        evaluation = {
            "positive_count": 600,
            "negative_count": 600,
            "metrics": {},
        }
        gate = evaluate_image_detector_l4_gate(evaluation)
        self.assertEqual(gate["l4_status"], "blocked")
        self.assertIn("auroc_missing", gate["l4_blockers"])
        self.assertIn("average_precision_missing", gate["l4_blockers"])


if __name__ == "__main__":
    unittest.main()
