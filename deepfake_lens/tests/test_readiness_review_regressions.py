from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import float_value, object_list, object_value
from deepfake_lens.readiness import build_readiness_report
from deepfake_lens.readiness_claim_governance import public_dataset_gate_failed, required_public_dataset_gate


class ReadinessReviewRegressionsTest(unittest.TestCase):
    def test_final_review_boundary_remains_l3_image_lane_pilot_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_final_review_boundary_fixture(root)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=paths["audio"],
                video_path=paths["video"],
                quality_path=paths["quality"],
            )

            scorecard = object_value(report["detector_performance_scorecard"])
            actual = object_value(scorecard["actual_detector_performance"])
            repeatability = object_value(scorecard["pipeline_repeatability"])
            blocked_gates = {str(item) for item in object_list(scorecard["blocked_gates"])}

            self.assertEqual(report["decision"], "sample_only")
            self.assertEqual(object_value(object_value(report["modality_readiness"])["image"])["status"], "L3")
            self.assertEqual(actual["score"], 6.2)
            self.assertEqual(actual["status"], "L3-image-lane-pilot")
            self.assertEqual(repeatability["status"], "accounting-only")
            self.assertIn("video:L3:negative_samples_below_100", blocked_gates)
            self.assertIn("audio:L3:metric_basis_missing", blocked_gates)

    def test_w13_style_accounting_cannot_raise_actual_detector_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_final_review_boundary_fixture(root)
            benchmark = json.loads(paths["benchmark"].read_text(encoding="utf-8"))
            benchmark["public_benchmark_farm"] = {
                "datasets": 16,
                "validation_attempts": 100,
                "finding": "repeatability/accounting only",
            }
            _ = paths["benchmark"].write_text(json.dumps(benchmark), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=paths["audio"],
                video_path=paths["video"],
                quality_path=paths["quality"],
            )

            scorecard = object_value(report["detector_performance_scorecard"])
            actual = object_value(scorecard["actual_detector_performance"])
            repeatability = object_value(scorecard["pipeline_repeatability"])

            self.assertEqual(actual["score"], 6.2)
            self.assertEqual(repeatability["score"], 8.8)

    def test_weak_modalities_are_not_averaged_away_by_actual_detector_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_readiness_l4_image_weak_modalities_fixture(root)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=paths["audio"],
                video_path=paths["video"],
                quality_path=paths["quality"],
            )

            scorecard = object_value(report["detector_performance_scorecard"])
            actual = object_value(scorecard["actual_detector_performance"])
            blocked_gates = {str(item) for item in object_list(scorecard["blocked_gates"])}

            self.assertEqual(object_value(object_value(report["modality_readiness"])["image"])["status"], "L4")
            actual_score = float_value(actual["score"])
            self.assertLess(actual_score, 8.5)
            self.assertIn("video:L3:negative_samples_below_100", blocked_gates)
            self.assertIn("audio:L3:metric_basis_missing", blocked_gates)

    def test_required_public_gate_fails_closed_when_no_required_rows_exist(self) -> None:
        gate = required_public_dataset_gate({"rows": []})
        blockers = {str(item) for item in object_list(gate["blockers"])}

        self.assertEqual(gate["status"], "failed")
        self.assertFalse(bool(gate["passed"]))
        self.assertTrue(public_dataset_gate_failed(gate))
        self.assertEqual(set(object_list(gate["missing_required_datasets"])), {"AIGC", "Defactify", "ForgeSpectrum", "X-AIGD"})
        self.assertIn("AIGC: required_dataset_missing", blockers)
        self.assertIn("Defactify: required_dataset_missing", blockers)
        self.assertIn("ForgeSpectrum: required_dataset_missing", blockers)
        self.assertIn("X-AIGD: required_dataset_missing", blockers)

    def test_count_only_audio_video_do_not_allow_limited_pilot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_count_only_multimodal_fixture(root)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=paths["audio"],
                video_path=paths["video"],
                quality_path=paths["quality"],
            )

            outcomes = object_value(report["outcomes"])
            modality = object_value(report["modality_readiness"])

            self.assertEqual(report["decision"], "sample_only")
            self.assertFalse(bool(report["multimodal_ready"]))
            self.assertEqual(object_value(modality["audio"])["status"], "sample-only")
            self.assertEqual(object_value(modality["video"])["status"], "sample-only")
            self.assertFalse(bool(object_value(outcomes["limited_pilot"])["allowed"]))


def _write_count_only_multimodal_fixture(root: Path) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    payloads: dict[str, object] = {
        "release": {
            "version": "deepfake-lens-release-check-v1",
            "status": "sample_ready",
            "ready": False,
            "sample_ready": True,
            "ready_for_docs": True,
            "ready_for_security_privacy": True,
            "ready_for_evidence_release": True,
            "ready_for_model_release": False,
            "release_blockers": [],
            "full_release_limitations": [],
        },
        "scan": {"summary": {"total": 4, "analyzed": 4}, "items": [{"path": "sample.png", "kind": "image", "result": {"score": 80}}]},
        "benchmark": {
            "rows": [
                {
                    "name": "image-heldout",
                    "samples": 200,
                    "positive_samples": 100,
                    "negative_samples": 100,
                    "false_positive_rate": 0.05,
                    "false_negative_rate": 0.05,
                    "recall": 0.95,
                    "auroc": 0.8,
                    "average_precision": 0.8,
                    "quality_gate": {"status": "claimable"},
                },
                _passing_required_public_row("AIGC"),
                _passing_required_public_row("Defactify"),
                _passing_required_public_row("ForgeSpectrum"),
                _passing_required_public_row("X-AIGD"),
            ]
        },
        "claim": {"claim_level": "L2", "claim_strength": {"level": "L2"}, "limitations": []},
        "security": {"passed": True, "findings": []},
        "source_eval": {
            "ready": True,
            "ready_blockers": [],
            "evaluation_scope": {"resubstitution": False},
            "open_set_gate": {"passed": True},
            "source_claim_policy": {"allowed": True},
        },
        "audio": {"summary": {"count": 150}},
        "video": {"frame_count": 150},
        "quality": {"passed": True, "evidence": "full quality gate passed"},
    }
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _write_final_review_boundary_fixture(root: Path) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    payloads: dict[str, object] = {
        "release": {
            "version": "deepfake-lens-release-check-v1",
            "status": "sample_ready",
            "ready": False,
            "sample_ready": True,
            "ready_for_docs": True,
            "ready_for_security_privacy": True,
            "ready_for_evidence_release": True,
            "ready_for_model_release": False,
            "release_blockers": [],
            "full_release_limitations": [],
        },
        "scan": {"summary": {"total": 4, "analyzed": 4}, "items": [{"path": "sample.png", "kind": "image", "result": {"score": 80}}]},
        "benchmark": {
            "metric_delta": {"status": "improved", "claimable_metric_delta": True},
            "public_benchmark_farm": {
                "datasets": 16,
                "validation_attempts": 100,
                "finding": "repeatability/accounting only",
            },
            "rows": [
                {
                    "name": "image-heldout-l3",
                    "samples": 240,
                    "positive_samples": 120,
                    "negative_samples": 120,
                    "false_positive_rate": 0.041666666666666664,
                    "false_negative_rate": 0.325,
                    "recall": 0.675,
                    "auroc": 0.8511111111111112,
                    "average_precision": 0.899288613983541,
                    "expected_calibration_error": 0.1753333333333333,
                    "quality_gate": {"status": "claimable"},
                },
                _passing_required_public_row("AIGC"),
                _passing_required_public_row("Defactify"),
                _passing_required_public_row("ForgeSpectrum"),
                _passing_required_public_row("X-AIGD"),
            ]
        },
        "claim": {"claim_level": "L2", "claim_strength": {"level": "L2"}, "limitations": []},
        "security": {"passed": True, "findings": []},
        "source_eval": {
            "ready": True,
            "ready_blockers": [],
            "evaluation_scope": {"resubstitution": False},
            "open_set_gate": {"passed": True},
            "source_claim_policy": {"allowed": True},
        },
        "audio": {"summary": {"count": 14}},
        "video": {"frame_count": 3, "positive_samples": 3, "negative_samples": 0},
        "quality": {"passed": True, "evidence": "full quality gate passed"},
    }
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _write_readiness_l4_image_weak_modalities_fixture(root: Path) -> dict[str, Path]:
    paths = _write_final_review_boundary_fixture(root)
    benchmark = json.loads(paths["benchmark"].read_text(encoding="utf-8"))
    rows = object_list(benchmark["rows"])
    image = object_value(rows[0])
    image.update(
        {
            "name": "image-heldout-l4",
            "samples": 1000,
            "positive_samples": 500,
            "negative_samples": 500,
            "false_negative_rate": 0.10,
            "recall": 0.90,
            "auroc": 0.95,
            "average_precision": 0.95,
            "expected_calibration_error": 0.02,
        }
    )
    benchmark["independent_review"] = {"passed": True}
    benchmark["rows"] = [image, *rows[1:]]
    _ = paths["benchmark"].write_text(json.dumps(benchmark), encoding="utf-8")
    return paths


def _passing_required_public_row(name: str) -> dict[str, object]:
    return {
        "dataset": name,
        "name": f"{name} required public gate",
        "required_public_dataset": True,
        "samples": 1000,
        "positive_samples": 500,
        "negative_samples": 500,
        "recall": 0.9,
        "false_positive_rate": 0.01,
        "false_negative_rate": 0.1,
        "auroc": 0.8,
        "average_precision": 0.8,
        "quality_gate": {"status": "claimable"},
    }


if __name__ == "__main__":
    _ = unittest.main()
