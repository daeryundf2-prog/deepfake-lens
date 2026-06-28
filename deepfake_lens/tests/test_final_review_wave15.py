from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import object_rows, object_value
from deepfake_lens.readiness_claim_governance import PUBLIC_GATE_VERSION
from scripts.deepfake_final_review import build_final_review, render_markdown


class FinalReviewWave15Test(unittest.TestCase):
    def test_review_states_metric_deltas_and_honest_score_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline: dict[str, object] = {
                "decision": "sample_only",
                "overall_score": 6.4,
                "claim_level": "L2",
                "sub_scores": {"detector_performance": {"score": 6.4}},
            }
            final: dict[str, object] = {
                "decision": "blocked",
                "overall_score": 8.5,
                "claim_level": "L4",
                "sub_scores": {"detector_performance": {"score": 6.8}},
                "modality_readiness": {
                    "image": {"status": "blocked", "evidence": "metric-delta missing"},
                    "video": {"status": "L4", "evidence": "held-out fixture"},
                    "audio": {"status": "L4", "evidence": "held-out fixture"},
                    "source": {"status": "ready", "evidence": "open-set gate"},
                    "provenance": {"status": "unavailable", "evidence": "no verifier"},
                },
                "release_gate_blockers": [
                    {"id": "missing_metric_delta_evidence", "blocker": "metric delta missing"},
                ],
                "unsupported_lanes": [
                    {"lane": "provenance", "status": "unavailable", "reason": "no official verifier artifact"},
                ],
                "false_positive_notes": [{"name": "image", "false_positive_rate": 0.05}],
                "false_negative_notes": [{"name": "image", "false_negative_rate": 0.25}],
            }
            quality: dict[str, object] = {"passed": True}
            web_smoke: dict[str, object] = {"passed": True}
            image_benchmark: dict[str, object] = {
                "rows": [{"name": "image", "samples": 4, "recall": 0.0, "auroc": 0.5}]
            }

            review = build_final_review(
                baseline_readiness=baseline,
                final_readiness=final,
                quality_gate=quality,
                web_smoke=web_smoke,
                image_benchmark=image_benchmark,
                video_benchmark={},
                audio_benchmark={},
                source_eval={},
                provenance={},
                metric_delta={},
                evaluation_farm={},
                evidence_manifest={},
            )
            markdown = render_markdown(review)
            _ = (root / "review.md").write_text(markdown, encoding="utf-8")

        self.assertIn("Baseline vs Final Metric Deltas", markdown)
        self.assertIn("Claim Level Before/After", markdown)
        self.assertIn("Passed/Failed Lanes", markdown)
        self.assertIn("False Positive And False Negative Summary", markdown)
        self.assertIn("Known Unsupported Models/Datasets", markdown)
        self.assertIn("not evidence-supported", markdown)
        self.assertEqual(review["score_target_supported"], False)

    def test_review_consumes_fresh_eval_farm_and_evidence_manifest(self) -> None:
        review = build_final_review(
            baseline_readiness={"overall_score": 6.4, "sub_scores": {"detector_performance": {"score": 6.4}}},
            final_readiness={
                "decision": "blocked",
                "overall_score": 8.5,
                "claim_level": "L3",
                "sub_scores": {"detector_performance": {"score": 8.5}},
                "modality_readiness": {"image": {"status": "sample-ready", "evidence": "below L3"}},
            },
            quality_gate={"passed": True},
            web_smoke={"passed": True},
            image_benchmark={"rows": [{"name": "image", "samples": 24, "recall": 1.0}]},
            video_benchmark={},
            audio_benchmark={},
            source_eval={},
            provenance={},
            metric_delta={"status": "pass", "improvement_kinds": ["recall"]},
            evaluation_farm={
                "status": "pass",
                "freshness_gate": "fresh",
                "coverage": {"image": {"status": "pass", "trainable_packs": 1, "heldout_packs": 1}},
                "readiness_input_policy": {"fresh_only": True, "evaluation_only_training_allowed": False},
                "cache_manifest": {"packs": [{"role": "evaluation-only", "train_allowed": False}]},
            },
            evidence_manifest={"status": "pass", "summary": {"passed": 16, "failed": 0}},
        )
        markdown = render_markdown(review)

        self.assertEqual(object_value(review["fresh_benchmark_gate"])["status"], "pass")
        self.assertEqual(object_value(review["evidence_integrity"])["status"], "pass")
        self.assertTrue(bool(object_value(review["final_reviewer"])["claim_language_approved"]))
        self.assertFalse(bool(object_value(review["final_reviewer"])["strong_readiness_approved"]))
        self.assertIn("Fresh Benchmark Gate", markdown)
        self.assertIn("Evidence Integrity", markdown)
        self.assertIn("Final Reviewer Decision", markdown)

    def test_review_respects_readiness_score_target_and_governance_contract(self) -> None:
        review = build_final_review(
            baseline_readiness={"overall_score": 6.4, "sub_scores": {"detector_performance": {"score": 6.4}}},
            final_readiness={
                "decision": "ready",
                "overall_score": 9.5,
                "score_target_supported": False,
                "sub_scores": {"detector_performance": {"score": 9.5}},
                "release_gate_blockers": [],
                "claim_strength_governance": {
                    "commercial_grade_contract": {
                        "global_commercial_grade_allowed": False,
                        "global_commercial_grade_blockers": ["l4_modality_lanes_below_2"],
                    }
                },
            },
            quality_gate={"passed": True},
            web_smoke={"passed": True},
            image_benchmark={},
            video_benchmark={},
            audio_benchmark={},
            source_eval={},
            provenance={},
            metric_delta={"status": "pass"},
            evaluation_farm={
                "status": "pass",
                "freshness_gate": "fresh",
                "coverage": {},
                "readiness_input_policy": {"fresh_only": True, "evaluation_only_training_allowed": False},
                "cache_manifest": {"packs": []},
            },
            evidence_manifest={"status": "pass"},
        )
        reviewer = object_value(review["final_reviewer"])

        self.assertEqual(review["score_target_supported"], False)
        self.assertEqual(reviewer["strong_readiness_approved"], False)
        self.assertIn("bounded local triage", str(review["what_can_be_claimed"]))

    def test_review_rejects_malformed_public_gate_despite_green_contract_boolean(self) -> None:
        review = build_final_review(
            baseline_readiness={"overall_score": 6.4, "sub_scores": {"detector_performance": {"score": 6.4}}},
            final_readiness={
                "decision": "ready",
                "overall_score": 9.5,
                "score_target_supported": True,
                "sub_scores": {"detector_performance": {"score": 9.5}},
                "release_gate_blockers": [],
                "claim_strength_governance": {
                    "required_public_dataset_gate": {"version": PUBLIC_GATE_VERSION, "passed": True, "status": "passed"},
                    "commercial_grade_contract": {"global_commercial_grade_allowed": True},
                },
            },
            quality_gate={"passed": True},
            web_smoke={"passed": True},
            image_benchmark={},
            video_benchmark={},
            audio_benchmark={},
            source_eval={},
            provenance={},
            metric_delta={"status": "pass"},
            evaluation_farm={
                "status": "pass",
                "freshness_gate": "fresh",
                "coverage": {},
                "readiness_input_policy": {"fresh_only": True, "evaluation_only_training_allowed": False},
                "cache_manifest": {"packs": []},
            },
            evidence_manifest={"status": "pass"},
        )
        reviewer = object_value(review["final_reviewer"])

        self.assertEqual(review["score_target_supported"], False)
        self.assertEqual(reviewer["strong_readiness_approved"], False)
        self.assertIn("bounded local triage", str(review["what_can_be_claimed"]))

    def test_review_counts_audio_samples_from_audio_summary_payload(self) -> None:
        review = build_final_review(
            baseline_readiness={"overall_score": 6.4, "sub_scores": {"detector_performance": {"score": 6.4}}},
            final_readiness={
                "decision": "sample_only",
                "overall_score": 8.5,
                "sub_scores": {"detector_performance": {"score": 6.4}},
                "modality_readiness": {"audio": {"status": "sample-only", "evidence": "sample-only"}},
            },
            quality_gate={"passed": True},
            web_smoke={"passed": True},
            image_benchmark={},
            video_benchmark={},
            audio_benchmark={"sample_counts": {"total": 4}, "summary": {"count": 4}},
            source_eval={},
            provenance={},
            metric_delta={"status": "pass"},
            evaluation_farm={},
            evidence_manifest={"status": "pass"},
        )

        audio_rows = [row for row in object_rows(review.get("lanes")) if row.get("lane") == "audio"]
        self.assertEqual(audio_rows[0]["samples"], 4)


if __name__ == "__main__":
    _ = unittest.main()
