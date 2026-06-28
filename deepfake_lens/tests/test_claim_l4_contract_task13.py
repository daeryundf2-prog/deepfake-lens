from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.readiness_claim_governance import (
    PUBLIC_GATE_VERSION,
    build_claim_strength_governance,
    required_public_dataset_gate,
)
from deepfake_lens.readiness import build_readiness_report


class ClaimL4ContractTask13Test(unittest.TestCase):
    def test_commercial_grade_requires_l4_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_readiness_l4_image_fixture(root)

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

            governance = _dict(report["claim_strength_governance"])
            contract = _dict(governance["commercial_grade_contract"])
            image_lane = _dict(_dict(report["modality_readiness"])["image"])

            self.assertEqual(image_lane["status"], "L4")
            self.assertTrue(bool(contract["narrow_l4_claim_allowed"]))
            self.assertEqual(contract["max_claim_scope"], "image_lane_only")
            self.assertFalse(bool(contract["global_commercial_grade_allowed"]))
            self.assertFalse(bool(report["score_target_supported"]))
            self.assertIn("l4_modality_lanes_below_2", _list(contract["global_commercial_grade_blockers"]))

    def test_l4_claim_requires_five_hundred_positive_and_negative_holdout_samples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            holdout_path = root / "holdout.json"
            source_eval_path = root / "source-eval.json"
            model_card_path = root / "model-card.json"
            _ = scan_path.write_text(
                json.dumps({"items": [{"path": "sample.png", "result": {"score": 88, "content_class": "ai_generated"}}]}),
                encoding="utf-8",
            )
            _write_holdout_report(holdout_path, root)
            _write_source_eval(source_eval_path)
            _ = model_card_path.write_text(
                json.dumps({"model": {"ready": True}, "claims": {"allowed": ["source_attribution"], "forbidden": []}}),
                encoding="utf-8",
            )

            policy = build_claim_policy_report(
                scan_path=scan_path,
                holdout_report_path=holdout_path,
                source_eval_path=source_eval_path,
                model_card_path=model_card_path,
            )
            claim_strength = _dict(policy["claim_strength"])
            blockers = _list(claim_strength.get("blockers"))

            self.assertEqual(claim_strength["level"], "L3")
            self.assertIn("positive_sample_count_below_500", blockers)
            self.assertIn("negative_sample_count_below_500", blockers)

    def test_readiness_l4_gate_requires_strong_metrics_and_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_readiness_l4_image_fixture(root)
            benchmark = json.loads(paths["benchmark"].read_text(encoding="utf-8"))
            rows = _list(benchmark["rows"])
            image = _dict(rows[0])
            image.update(
                {
                    "auroc": 0.89,
                    "average_precision": 0.89,
                    "false_negative_rate": 0.21,
                    "recall": 0.79,
                    "expected_calibration_error": 0.06,
                }
            )
            benchmark["rows"] = [image, *rows[1:]]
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

            image_lane = _dict(_dict(report["modality_readiness"])["image"])
            scorecard = _dict(report["detector_performance_scorecard"])
            blocked_gates = {str(item) for item in _list(scorecard["blocked_gates"])}

            self.assertNotEqual(image_lane["status"], "L4")
            self.assertIn("image:L4:auroc_below_0.90", blocked_gates)
            self.assertIn("image:L4:average_precision_below_0.90", blocked_gates)
            self.assertIn("image:L4:false_negative_rate_above_0.20", blocked_gates)
            self.assertIn("image:L4:expected_calibration_error_above_0.05", blocked_gates)

    def test_required_public_gate_fails_when_required_datasets_are_missing(self) -> None:
        benchmark: dict[str, object] = {
            "rows": [
                {
                    "dataset": "AIGC",
                    "name": "AIGC heldout",
                    "required_public_dataset": True,
                    "samples": 1000,
                    "positive_samples": 500,
                    "negative_samples": 500,
                    "recall": 0.9,
                    "false_positive_rate": 0.01,
                }
            ]
        }

        gate = required_public_dataset_gate(benchmark)
        governance = build_claim_strength_governance({"image": {"status": "L4"}, "video": {"status": "L4"}}, gate)
        contract = _dict(governance["commercial_grade_contract"])
        blockers = _list(gate["blockers"])

        self.assertFalse(bool(gate["passed"]))
        self.assertIn("Defactify: required_dataset_missing", blockers)
        self.assertIn("ForgeSpectrum: required_dataset_missing", blockers)
        self.assertIn("X-AIGD: required_dataset_missing", blockers)
        self.assertFalse(bool(contract["global_commercial_grade_allowed"]))
        self.assertIn("required_public_dataset_gate_failed", _list(contract["global_commercial_grade_blockers"]))

    def test_claim_governance_fails_closed_when_public_gate_is_missing(self) -> None:
        governance = build_claim_strength_governance(
            {"image": {"status": "L4"}, "video": {"status": "L4"}},
            {},
        )
        contract = _dict(governance["commercial_grade_contract"])

        self.assertFalse(bool(contract["global_commercial_grade_allowed"]))
        self.assertEqual(contract["max_claim_scope"], "sample_only")
        self.assertIn("required_public_dataset_gate_failed", _list(contract["global_commercial_grade_blockers"]))

    def test_claim_governance_fails_closed_for_malformed_success_gate(self) -> None:
        governance = build_claim_strength_governance(
            {"image": {"status": "L4"}, "video": {"status": "L4"}},
            {"version": PUBLIC_GATE_VERSION, "passed": True, "status": "passed"},
        )
        contract = _dict(governance["commercial_grade_contract"])

        self.assertFalse(bool(contract["global_commercial_grade_allowed"]))
        self.assertEqual(contract["max_claim_scope"], "sample_only")
        self.assertIn("required_public_dataset_gate_failed", _list(contract["global_commercial_grade_blockers"]))

    def test_required_public_gate_rejects_name_only_dataset_rows(self) -> None:
        benchmark: dict[str, object] = {
            "rows": [
                _name_only_required_public_row("AIGC"),
                _name_only_required_public_row("Defactify"),
                _name_only_required_public_row("ForgeSpectrum"),
                _name_only_required_public_row("X-AIGD"),
            ]
        }

        gate = required_public_dataset_gate(benchmark)
        governance = build_claim_strength_governance({"image": {"status": "L4"}, "video": {"status": "L4"}}, gate)
        blockers = "\n".join(str(item) for item in _list(gate["blockers"]))
        contract = _dict(governance["commercial_grade_contract"])

        self.assertFalse(bool(gate["passed"]))
        self.assertIn("required_dataset_metadata_missing", blockers)
        self.assertEqual(set(_list(gate["missing_required_datasets"])), {"AIGC", "Defactify", "ForgeSpectrum", "X-AIGD"})
        self.assertFalse(bool(contract["global_commercial_grade_allowed"]))

    def test_required_public_gate_rejects_tiny_sample_rows(self) -> None:
        benchmark: dict[str, object] = {
            "rows": [
                _tiny_required_public_row("AIGC"),
                _tiny_required_public_row("Defactify"),
                _tiny_required_public_row("ForgeSpectrum"),
                _tiny_required_public_row("X-AIGD"),
            ]
        }

        gate = required_public_dataset_gate(benchmark)
        governance = build_claim_strength_governance({"image": {"status": "L4"}, "video": {"status": "L4"}}, gate)
        blockers = "\n".join(str(item) for item in _list(gate["blockers"]))
        contract = _dict(governance["commercial_grade_contract"])

        self.assertFalse(bool(gate["passed"]))
        self.assertIn("positive_sample_count_below_500", blockers)
        self.assertIn("negative_sample_count_below_500", blockers)
        self.assertFalse(bool(contract["global_commercial_grade_allowed"]))
        self.assertIn("required_public_dataset_gate_failed", _list(contract["global_commercial_grade_blockers"]))


def _write_holdout_report(path: Path, root: Path) -> None:
    _ = path.write_text(
        json.dumps(
            {
                "version": "holdout-calibration-report-v1",
                "root": str(root),
                "manifest_path": str(root / "manifest.json"),
                "calibration_split": ["val"],
                "test_split": ["test"],
                "test_evaluation": {
                    "threshold": 52,
                    "threshold_source": "holdout_calibration",
                    "metrics": {
                        "samples": 500,
                        "true_positive": 250,
                        "false_positive": 0,
                        "true_negative": 250,
                        "false_negative": 0,
                        "recall": 1.0,
                        "false_positive_rate": 0.0,
                        "auroc": 0.9,
                        "average_precision": 0.9,
                    },
                    "robustness": {
                        "jpeg_q75": {"samples": 40, "false_positive_rate": 0.05, "recall": 0.8, "auroc": 0.86, "average_precision": 0.86},
                        "resize_512": {"samples": 40, "false_positive_rate": 0.04, "recall": 0.75, "auroc": 0.88, "average_precision": 0.87},
                    },
                },
            }
        ),
        encoding="utf-8",
    )


def _write_source_eval(path: Path) -> None:
    _ = path.write_text(
        json.dumps(
            {
                "samples": 20,
                "evaluation_scope": {"resubstitution": False},
                "metrics": {
                    "top1_accuracy": 0.8,
                    "classified_rate": 0.8,
                    "open_set_false_attribution_rate": 0.0,
                    "source_expected_calibration_error": 0.05,
                },
                "heldout_claim_gate": {
                    "source_attribution_allowed": True,
                    "max_allowed_claim": "source_attribution",
                    "blockers": [],
                    "robustness_transform_report": {"available": True, "passed": True, "blockers": []},
                },
            }
        ),
        encoding="utf-8",
    )


def _write_readiness_l4_image_fixture(root: Path) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    payloads: dict[str, object] = {
        "release": {
            "version": "deepfake-lens-release-check-v1",
            "status": "ready",
            "ready": True,
            "sample_ready": True,
            "ready_for_docs": True,
            "ready_for_security_privacy": True,
            "ready_for_evidence_release": True,
            "ready_for_model_release": True,
            "release_blockers": [],
            "full_release_limitations": [],
        },
        "scan": {"summary": {"total": 1}, "items": [{"path": "sample.png", "result": {"score": 90, "content_class": "ai_generated"}}]},
        "benchmark": {
            "independent_review": {"passed": True},
            "metric_delta": {"status": "improved", "baseline": "frozen"},
            "rows": [
                {
                    "name": "image-heldout-l4",
                    "samples": 1000,
                    "positive_samples": 500,
                    "negative_samples": 500,
                    "recall": 0.9,
                    "false_positive_rate": 0.01,
                    "false_negative_rate": 0.1,
                    "auroc": 0.95,
                    "average_precision": 0.95,
                    "expected_calibration_error": 0.02,
                    "quality_gate": {"status": "claimable"},
                },
                _passing_required_public_row("AIGC"),
                _passing_required_public_row("Defactify"),
                _passing_required_public_row("ForgeSpectrum"),
                _passing_required_public_row("X-AIGD"),
            ],
        },
        "claim": {"claim_level": "L4", "claim_strength": {"level": "L4"}, "limitations": []},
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
        "auroc": 0.95,
        "average_precision": 0.95,
        "quality_gate": {"status": "claimable"},
    }


def _name_only_required_public_row(name: str) -> dict[str, object]:
    row = _passing_required_public_row(name)
    _ = row.pop("required_public_dataset")
    row["name"] = f"{name} copied label without public dataset proof"
    return row


def _tiny_required_public_row(name: str) -> dict[str, object]:
    row = _passing_required_public_row(name)
    row["samples"] = 2
    row["positive_samples"] = 1
    row["negative_samples"] = 1
    return row


def _dict(value: object) -> dict[str, object]:
    return object_value(value)


def _list(value: object) -> list[object]:
    return object_list(value)


if __name__ == "__main__":
    _ = unittest.main()
