from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import object_rows, object_value
from deepfake_lens.readiness import build_readiness_report


class ReadinessReleaseGatesWave12Test(unittest.TestCase):
    def test_release_gate_blockers_prevent_l4_readiness_when_artifacts_are_untrusted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_l4_like_evidence(
                root,
                benchmark_overrides={
                    "metric_delta": {"status": "missing"},
                    "freshness": {"status": "stale", "artifact_age_days": 120},
                    "split_leakage": {"status": "hidden-test-leakage", "split_role": "hidden-final"},
                },
                release_overrides={
                    "provenance_verifiers": [
                        {"name": "synthid", "status": "unsupported", "treated_as_pass": True}
                    ]
                },
            )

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

            blocker_ids = {str(item.get("id", "")) for item in object_rows(report.get("release_gate_blockers"))}
            self.assertEqual(report["decision"], "blocked")
            self.assertIn("missing_metric_delta_evidence", blocker_ids)
            self.assertIn("stale_benchmark_artifact", blocker_ids)
            self.assertIn("hidden_test_leakage", blocker_ids)
            self.assertIn("unsupported_optional_verifier_treated_as_pass", blocker_ids)
            modality = _dict(report.get("modality_readiness"))
            image = _dict(modality.get("image"))
            self.assertEqual(image.get("status"), "blocked")
            detector = _dict(_dict(report.get("sub_scores")).get("detector_performance"))
            self.assertLess(_float(detector.get("score")), 9.5)

    def test_modality_readiness_exposes_l4_and_provenance_verified_states(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_l4_like_evidence(root)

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

            modality = _dict(report.get("modality_readiness"))
            self.assertEqual(_dict(modality.get("image")).get("status"), "L4")
            self.assertEqual(_dict(modality.get("audio")).get("status"), "L4")
            self.assertEqual(_dict(modality.get("video")).get("status"), "L4")
            self.assertEqual(_dict(modality.get("source")).get("status"), "ready")
            self.assertEqual(_dict(modality.get("provenance")).get("status"), "verified")
            self.assertEqual(report.get("release_gate_blockers"), [])

    def test_standalone_metric_delta_evidence_satisfies_release_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_l4_like_evidence(root, benchmark_overrides={"metric_delta": {"status": "missing"}})
            metric_delta = root / "artifacts" / "metric-delta.json"
            _ = metric_delta.write_text(json.dumps({"status": "pass", "improvement_kinds": ["recall"]}), encoding="utf-8")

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
                metric_delta_path=metric_delta,
            )

            blocker_ids = {str(item.get("id", "")) for item in object_rows(report.get("release_gate_blockers"))}
            self.assertNotIn("missing_metric_delta_evidence", blocker_ids)
            self.assertEqual(_dict(report.get("evidence_paths")).get("metric_delta"), str(metric_delta))

    def test_sample_only_readiness_exposes_score_target_not_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_l4_like_evidence(
                root,
                benchmark_overrides={
                    "rows": [
                        {
                            "name": "image held-out smoke",
                            "modality": "image",
                            "samples": 4,
                            "quality_gate": {"status": "claimable"},
                        }
                    ]
                },
            )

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
            self.assertIs(report.get("score_target_supported"), False)

    def test_audio_benchmark_rows_are_sample_only_not_unsupported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_l4_like_evidence(root)
            _ = paths["audio"].write_text(
                json.dumps(
                    {
                        "rows": [
                            {
                                "name": "audio held-out smoke",
                                "audio_summary": {"samples": 2},
                                "samples": 2,
                                "metrics": {"eer": 0.1},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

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

            audio = _dict(_dict(report.get("modality_readiness")).get("audio"))
            self.assertEqual(audio.get("status"), "sample-only")
            self.assertEqual(audio.get("samples"), 2)


def _write_l4_like_evidence(
    root: Path,
    *,
    benchmark_overrides: dict[str, object] | None = None,
    release_overrides: dict[str, object] | None = None,
) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    payloads: dict[str, dict[str, object]] = {
        "release": {
            "version": "deepfake-lens-release-check-v1",
            "status": "ready",
            "ready": True,
            "sample_ready": True,
            "ready_for_docs": True,
            "ready_for_security_privacy": True,
            "ready_for_evidence_release": True,
            "release_blockers": [],
            "full_release_limitations": [],
            "provenance_verifiers": [{"name": "c2pa", "status": "verified", "valid": True}],
        },
        "scan": {"summary": {"total": 2}, "items": [{"path": "ai.png"}, {"path": "real.png"}]},
        "benchmark": {
            "metric_delta": {"status": "improved", "baseline": "frozen"},
            "freshness": {"status": "fresh", "artifact_age_days": 1},
            "split_leakage": {"status": "passed"},
            "independent_review": {"passed": True},
            "rows": [
                {
                    "name": "image held-out L4",
                    "modality": "image",
                    "samples": 1200,
                    "positive_samples": 600,
                    "negative_samples": 600,
                    "false_positive_rate": 0.02,
                    "false_negative_rate": 0.2,
                    "recall": 0.8,
                    "auroc": 0.91,
                    "average_precision": 0.9,
                    "quality_gate": {"status": "claimable"},
                },
                *_required_public_rows(),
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
        "audio": {
            "summary": {"count": 1200},
            "positive_samples": 600,
            "negative_samples": 600,
            "metrics": {"eer": 0.1, "false_positive_rate": 0.03, "false_negative_rate": 0.1},
        },
        "video": {
            "frame_count": 1200,
            "positive_samples": 600,
            "negative_samples": 600,
            "metrics": {"false_positive_rate": 0.03, "recall": 0.72, "auroc": 0.9, "average_precision": 0.89},
        },
        "quality": {"passed": True, "evidence": "full quality gate passed"},
    }
    if release_overrides:
        payloads["release"].update(release_overrides)
    if benchmark_overrides:
        payloads["benchmark"].update(benchmark_overrides)
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _required_public_rows() -> list[dict[str, object]]:
    return [
        {"dataset": name, "name": f"{name} required public gate", "required_public_dataset": True, "samples": 1000, "positive_samples": 500, "negative_samples": 500, "recall": 0.9, "false_positive_rate": 0.01, "false_negative_rate": 0.1, "auroc": 0.9, "average_precision": 0.9, "quality_gate": {"status": "claimable"}}
        for name in ("AIGC", "Defactify", "ForgeSpectrum", "X-AIGD")
    ]


def _dict(value: object) -> dict[str, object]:
    return object_value(value)


def _float(value: object) -> float:
    return float(value) if isinstance(value, int | float | str) else 0.0


if __name__ == "__main__":
    _ = unittest.main()
