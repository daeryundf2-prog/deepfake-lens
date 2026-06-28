from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.readiness import build_readiness_report


class ClaimReadinessTask13Test(unittest.TestCase):
    def test_weak_public_recall_forces_sample_only_wording(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root, audio_samples=150, video_frames=150)
            benchmark = {
                "rows": [
                    _required_public_row("AIGC", recall=0.0, false_positive_rate=0.02),
                    _required_public_row("Defactify", recall=0.0, false_positive_rate=0.15),
                    _required_public_row("ForgeSpectrum", recall=0.1, false_positive_rate=0.02),
                    _required_public_row("X-AIGD", recall=0.1, false_positive_rate=0.02),
                ],
                "independent_review": {"passed": True},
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

            governance = _dict(report["claim_strength_governance"])
            public_gate = _dict(governance["required_public_dataset_gate"])
            blockers = "\n".join(str(item) for item in _list(public_gate["blockers"]))
            wording = "\n".join(str(item) for item in _list(governance["recommended_wording"]))

            self.assertEqual(report["decision"], "sample_only")
            self.assertFalse(bool(public_gate["passed"]))
            self.assertIn("AIGC", blockers)
            self.assertIn("Defactify", blockers)
            self.assertIn("ForgeSpectrum", blockers)
            self.assertIn("X-AIGD", blockers)
            self.assertIn("reliability not supported", wording)

    def test_sample_only_readiness_has_explicit_outcome_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root, audio_samples=0, video_frames=0)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                quality_path=paths["quality"],
            )

            self.assertEqual(report["decision"], "sample_only")
            self.assertEqual(report["overall_status"], "sample_ready")
            outcomes = _dict(report["outcomes"])
            self.assertTrue(_dict(outcomes["sample_ready"])["allowed"])
            self.assertFalse(_dict(outcomes["limited_pilot"])["allowed"])
            self.assertFalse(_dict(outcomes["ready"])["allowed"])
            self.assertIn("audio benchmark evidence is missing", "\n".join(_reasons(outcomes["limited_pilot"])))

    def test_count_only_audio_video_keep_readiness_sample_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root, audio_samples=150, video_frames=150)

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

            self.assertEqual(report["decision"], "sample_only")
            self.assertEqual(report["overall_status"], "sample_ready")
            outcomes = _dict(report["outcomes"])
            self.assertTrue(_dict(outcomes["sample_ready"])["allowed"])
            self.assertFalse(_dict(outcomes["limited_pilot"])["allowed"])
            self.assertFalse(_dict(outcomes["ready"])["allowed"])

    def test_claim_policy_surfaces_wording_limits_and_artifact_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root, audio_samples=0, video_frames=0)

            policy = build_claim_policy_report(
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                source_eval_path=paths["source_eval"],
            )

            self.assertIn("allowed_wording", policy)
            self.assertIn("forbidden_wording", policy)
            self.assertIn("why_not_stronger", policy)
            self.assertIn("evidence_basis", policy)
            self.assertIn("claim_artifact_manifest", policy)
            manifest = _dict(policy["claim_artifact_manifest"])
            self.assertEqual(manifest["version"], "deepfake-lens-claim-artifact-manifest-v1")
            self.assertGreaterEqual(len(_list(manifest["artifacts"])), 1)

    def test_claim_policy_stale_source_eval_without_known_sources_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            source_eval_path = root / "source-eval.json"
            model_card_path = root / "model-card.json"
            _ = scan_path.write_text(json.dumps(_scan_with_source_hint(), ensure_ascii=False), encoding="utf-8")
            _ = source_eval_path.write_text(json.dumps(_legacy_open_set_contaminated_source_eval(), ensure_ascii=False), encoding="utf-8")
            _ = model_card_path.write_text(json.dumps(_ready_source_model_card(), ensure_ascii=False), encoding="utf-8")

            policy = build_claim_policy_report(
                scan_path=scan_path,
                source_eval_path=source_eval_path,
                model_card_path=model_card_path,
            )
            claim_levels = _dict(policy["claim_levels"])
            source_attribution = _dict(claim_levels["source_attribution"])
            contract = _dict(policy["source_claim_contract"])
            evidence = _dict(_dict(policy["evidence"])["source_eval"])
            w7_gate = _dict(evidence["w7_source_attribution_gate"])

            self.assertEqual(policy["max_allowed_level"], "source_hint")
            self.assertFalse(source_attribution["allowed"])
            self.assertFalse(contract["source_attribution_allowed"])
            self.assertFalse(contract["exact_generator_claim_allowed"])
            self.assertFalse(w7_gate["source_attribution_allowed"])
            self.assertEqual(w7_gate["best_allowed_level"], "source_hint")

    def test_release_ready_true_still_blocks_ready_when_evidence_lane_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root, audio_samples=0, video_frames=0)
            release: dict[str, object] = {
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
            }
            _ = paths["release"].write_text(json.dumps(release), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                quality_path=paths["quality"],
            )

            self.assertEqual(report["decision"], "sample_only")
            self.assertFalse(_dict(_dict(report["outcomes"])["ready"])["allowed"])

    def test_l3_claim_requires_one_hundred_positive_and_negative_holdout_samples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            holdout_path = root / "holdout.json"
            _ = scan_path.write_text(
                json.dumps({"items": [{"path": "sample.png", "result": {"score": 88, "content_class": "ai_generated"}}]}),
                encoding="utf-8",
            )
            _ = holdout_path.write_text(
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
                                "samples": 100,
                                "true_positive": 45,
                                "false_positive": 5,
                                "true_negative": 45,
                                "false_negative": 5,
                                "recall": 0.9,
                                "false_positive_rate": 0.1,
                                "auroc": 0.8,
                                "average_precision": 0.8,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )

            policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=holdout_path)
            blockers = _list(_dict(policy["claim_strength"]).get("blockers"))

            self.assertEqual(_dict(policy["claim_strength"])["level"], "L2")
            self.assertIn("positive_sample_count_below_100", blockers)
            self.assertIn("negative_sample_count_below_100", blockers)


def _write_evidence(root: Path, *, audio_samples: int, video_frames: int) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    release: dict[str, object] = {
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
    }
    scan = {
        "summary": {"total": 4, "analyzed": 4},
        "items": [{"path": "sample.png", "kind": "image", "result": {"score": 80, "content_class": "ai_generated"}}],
    }
    benchmark = {
        "rows": [
            {
                "name": "image-heldout",
                "samples": 150,
                "false_positive_rate": 0.05,
                "false_negative_rate": 0.05,
                "quality_gate": {"status": "claimable"},
            }
        ]
    }
    claim: dict[str, object] = {"claim_level": "L2", "claim_strength": {"level": "L2"}, "limitations": []}
    security: dict[str, object] = {"passed": True, "findings": []}
    source_eval: dict[str, object] = {
        "ready": True,
        "ready_blockers": [],
        "evaluation_scope": {"resubstitution": False},
        "open_set_gate": {"passed": True},
        "source_claim_policy": {"allowed": True},
    }
    quality = {"passed": True, "evidence": "full quality gate passed"}
    payloads: dict[str, object] = {
        "release": release,
        "scan": scan,
        "benchmark": benchmark,
        "claim": claim,
        "security": security,
        "source_eval": source_eval,
        "quality": quality,
    }
    if audio_samples:
        payloads["audio"] = {"summary": {"count": audio_samples}}
    if video_frames:
        payloads["video"] = {"frame_count": video_frames}
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _required_public_row(name: str, *, recall: float, false_positive_rate: float) -> dict[str, object]:
    false_negative = max(0.0, 1.0 - recall)
    return {
        "name": name,
        "required_public_dataset": True,
        "samples": 200,
        "positive_samples": 100,
        "negative_samples": 100,
        "recall": recall,
        "false_positive_rate": false_positive_rate,
        "false_negative_rate": false_negative,
        "auroc": 0.9,
        "average_precision": 0.9,
        "quality_gate": {"status": "claimable"},
    }


def _scan_with_source_hint() -> dict[str, object]:
    return {
        "items": [
            {
                "path": "sample.png",
                "result": {
                    "score": 92,
                    "content_class": "ai_generated",
                    "source_guess": {"label": "flux", "confidence": "high"},
                },
            }
        ]
    }


def _legacy_open_set_contaminated_source_eval() -> dict[str, object]:
    return {
        "available": True,
        "samples": 125,
        "evaluation_scope": {"resubstitution": False},
        "per_source": {
            "flux": {"samples": 50, "top1": 50},
            "midjourney-niji": {"samples": 75, "top1": 75},
        },
        "metrics": {
            "macro_f1": 0.82,
            "top1_accuracy": 0.91,
            "classified_rate": 1.0,
            "open_set_false_attribution_rate": 0.0,
            "open_set_unknown_recall": 1.0,
        },
        "calibration_metrics": {"expected_calibration_error": 0.02},
        "open_set": {"unseen_samples": 75, "false_attribution_rate": 0.0},
        "open_set_gate": {"passed": True, "blockers": []},
        "heldout_claim_gate": {
            "source_attribution_allowed": True,
            "max_allowed_claim": "source_attribution",
            "blockers": [],
            "robustness_transform_report": {
                "available": True,
                "passed": True,
                "blockers": [],
            },
        },
        "source_claim_policy": {"allowed": True, "blockers": []},
    }


def _ready_source_model_card() -> dict[str, object]:
    return {"model": {"ready": True, "ready_blockers": []}, "claims": {"allowed": ["source_attribution"]}}


def _dict(value: object) -> dict[str, object]:
    return object_value(value)


def _list(value: object) -> list[object]:
    return object_list(value)


def _reasons(value: object) -> list[str]:
    return [str(item) for item in _list(_dict(value).get("reasons"))]


if __name__ == "__main__":
    _ = unittest.main()
