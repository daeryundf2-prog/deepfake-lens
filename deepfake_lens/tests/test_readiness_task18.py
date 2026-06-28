from __future__ import annotations

import json
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from deepfake_lens.json_types import object_list, object_rows, object_value
from deepfake_lens.readiness import build_readiness_report, write_readiness_markdown, write_readiness_report

_JSON_LOADS: Callable[[str], object] = json.loads


class ReadinessTask18Test(unittest.TestCase):
    def test_readiness_report_scores_and_lists_weak_lanes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
            )

            self.assertEqual(report["version"], "deepfake-lens-commercial-readiness-v1")
            self.assertEqual(report["decision"], "sample_only")
            self.assertLess(_float(report.get("overall_score")), 9.5)
            sub_scores = _mapping(report.get("sub_scores"))
            for key in (
                "detector_performance",
                "claim_honesty",
                "reproducibility",
                "product_ux",
                "security_privacy",
                "code_quality",
                "docs",
            ):
                self.assertIn(key, sub_scores)
            unsupported = _lanes(report["unsupported_lanes"])
            self.assertIn("audio triage", unsupported)
            self.assertIn("video frame triage", unsupported)
            self.assertIn("audio benchmark evidence is missing", "\n".join(_blocker_text(report)))

    def test_audio_missing_report_does_not_claim_multimodal_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            output = root / "audio-missing.json"
            markdown = root / "audio-missing.md"

            report = write_readiness_report(
                output,
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
            )
            write_readiness_markdown(markdown, report)

            self.assertTrue(output.exists())
            self.assertTrue(markdown.exists())
            self.assertEqual(report["decision"], "sample_only")
            self.assertFalse(report["multimodal_ready"])
            unsupported = _lanes(report["unsupported_lanes"])
            self.assertEqual(unsupported["audio triage"]["status"], "unsupported/sample-only")

    def test_explicit_bad_evidence_path_is_a_high_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            report = build_readiness_report(root, release_path=root / "missing-release.json")

            self.assertEqual(report["decision"], "blocked")
            self.assertIn("could not read release evidence path", "\n".join(_blocker_text(report)))
            errors = _list(report.get("evidence_path_errors"))
            self.assertEqual(_mapping(errors[0]).get("label"), "release")

    def test_source_ready_flag_still_requires_open_set_and_claim_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            source_eval: dict[str, object] = {
                "ready": True,
                "ready_blockers": [],
                "evaluation_scope": {"resubstitution": True},
                "open_set_gate": {"passed": False},
                "source_claim_policy": {"allowed": False},
            }
            _ = paths["source_eval"].write_text(json.dumps(source_eval), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
            )

            unsupported = _lanes(report["unsupported_lanes"])
            self.assertIn("source attribution", unsupported)
            blockers = "\n".join(_blocker_text(report))
            self.assertIn("resubstitution", blockers)
            self.assertIn("open-set gate did not pass", blockers)
            self.assertIn("claim policy is not allowed", blockers)

    def test_sample_audio_video_do_not_make_multimodal_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            audio = root / "audio.json"
            video = root / "video.json"
            _ = audio.write_text(json.dumps({"summary": {"count": 2}, "items": [{}, {}]}), encoding="utf-8")
            _ = video.write_text(json.dumps({"frame_count": 4, "videos": [{"frame_count": 4}]}), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=audio,
                video_path=video,
            )
            markdown = root / "readiness.md"
            write_readiness_markdown(markdown, report)

            self.assertFalse(report["multimodal_ready"])
            self.assertIn("audio evidence is sample-only", "\n".join(_blocker_text(report)))
            self.assertIn("audio triage: limited/sample-only", markdown.read_text(encoding="utf-8"))

    def test_audio_summary_count_artifact_stays_below_multimodal_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            audio = root / "audio.json"
            video = root / "video.json"
            _ = audio.write_text(json.dumps({"summary": {"count": 150}}), encoding="utf-8")
            _ = video.write_text(json.dumps({"frame_count": 150}), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=audio,
                video_path=video,
            )

            self.assertFalse(report["multimodal_ready"])

    def test_audio_benchmark_rows_without_l3_metrics_stay_below_multimodal_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            audio = root / "audio-benchmark.json"
            video = root / "video.json"
            _ = audio.write_text(
                json.dumps(
                    {
                        "version": "benchmark-v1",
                        "rows": [
                            {
                                "name": "off+audio-profile",
                                "samples": 150,
                                "audio_summary": {"samples": 150},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _ = video.write_text(json.dumps({"frame_count": 150}), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=audio,
                video_path=video,
            )
            audio_lane = _lanes(report["working_lanes"])["audio triage"]

            self.assertFalse(report["multimodal_ready"])
            self.assertEqual(audio_lane["samples"], 150)

    def test_pilot_decision_requires_code_quality_floor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            release = _mapping(_JSON_LOADS(paths["release"].read_text(encoding="utf-8")))
            release.update({"status": "ready", "ready": True, "sample_ready": True, "full_release_limitations": []})
            _ = paths["release"].write_text(json.dumps(release), encoding="utf-8")
            benchmark = _mapping(_JSON_LOADS(paths["benchmark"].read_text(encoding="utf-8")))
            rows = object_rows(benchmark.get("rows"))
            rows[0]["samples"] = 150
            rows[0]["quality_gate"] = {"status": "claimable"}
            benchmark["rows"] = rows
            _ = paths["benchmark"].write_text(json.dumps(benchmark), encoding="utf-8")
            source_eval: dict[str, object] = {
                "ready": True,
                "ready_blockers": [],
                "evaluation_scope": {"resubstitution": False},
                "open_set_gate": {"passed": True},
                "source_claim_policy": {"allowed": True},
            }
            _ = paths["source_eval"].write_text(json.dumps(source_eval), encoding="utf-8")
            audio = root / "audio.json"
            video = root / "video.json"
            _ = audio.write_text(json.dumps({"summary": {"count": 150}}), encoding="utf-8")
            _ = video.write_text(json.dumps({"frame_count": 150}), encoding="utf-8")
            quality = root / "quality.json"
            _ = quality.write_text(json.dumps({"scoped_passed": True, "passed": False, "evidence": "targeted checks passed; project static errors remain"}), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=audio,
                video_path=video,
                quality_path=quality,
            )

            self.assertEqual(report["decision"], "sample_only")
            self.assertIn("code_quality score", "\n".join(_blocker_text(report)))

    def test_limited_pilot_requires_multimodal_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_evidence(root)
            release = _mapping(_JSON_LOADS(paths["release"].read_text(encoding="utf-8")))
            release.update({"status": "sample_ready", "ready": False, "sample_ready": True, "full_release_limitations": []})
            _ = paths["release"].write_text(json.dumps(release), encoding="utf-8")
            benchmark = _mapping(_JSON_LOADS(paths["benchmark"].read_text(encoding="utf-8")))
            rows = object_rows(benchmark.get("rows"))
            rows[0]["samples"] = 150
            rows[0]["false_negative_rate"] = 0.0
            rows[0]["quality_gate"] = {"status": "claimable"}
            benchmark["rows"] = rows
            _ = paths["benchmark"].write_text(json.dumps(benchmark), encoding="utf-8")
            claim = _mapping(_JSON_LOADS(paths["claim"].read_text(encoding="utf-8")))
            claim["claim_level"] = "L2"
            claim["claim_strength"] = {"level": "L2"}
            claim["limitations"] = []
            _ = paths["claim"].write_text(json.dumps(claim), encoding="utf-8")
            source_eval: dict[str, object] = {
                "ready": True,
                "ready_blockers": [],
                "evaluation_scope": {"resubstitution": False},
                "open_set_gate": {"passed": True},
                "source_claim_policy": {"allowed": True},
            }
            _ = paths["source_eval"].write_text(json.dumps(source_eval), encoding="utf-8")
            quality = root / "quality.json"
            _ = quality.write_text(json.dumps({"passed": True, "evidence": "full quality gate passed"}), encoding="utf-8")

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                quality_path=quality,
            )

            self.assertFalse(report["multimodal_ready"])
            self.assertEqual(report["decision"], "sample_only")
            self.assertIn("audio benchmark evidence is missing", "\n".join(_blocker_text(report)))


def _write_evidence(root: Path) -> dict[str, Path]:
    artifacts = root / "artifacts"
    artifacts.mkdir()
    release = {
        "version": "deepfake-lens-release-check-v1",
        "status": "sample_ready",
        "ready": False,
        "sample_ready": True,
        "ready_for_docs": True,
        "ready_for_security_privacy": True,
        "ready_for_evidence_release": True,
        "ready_for_model_release": False,
        "release_blockers": [],
        "full_release_limitations": [
            "full model release requires at least one claimable model benchmark row",
            "source attribution gate: source model is missing or ready=false",
        ],
        "benchmark_artifact_checks": {"ready": True},
        "claim_strength_evidence": {"ready": True, "level": "L2"},
        "profile_inventory_evidence": {"ready": True},
        "docs_evidence": {"ready": True},
        "security_privacy_evidence": {"ready": True},
    }
    scan = {
        "summary": {"total": 4, "analyzed": 4, "high": 1, "medium": 1, "low": 2},
        "items": [
            {"path": "real-image.png", "kind": "image", "result": {"score": 80, "content_class": "ai_generated"}},
            {"path": "ai-image.png", "kind": "image", "result": {"score": 0, "content_class": "camera_or_human_likely"}},
            {"path": "audio.wav", "kind": "audio", "status": "unsupported"},
            {"path": "video.mp4", "kind": "video", "status": "unsupported"},
        ],
    }
    benchmark = {
        "rows": [
            {
                "name": "sample image lane",
                "samples": 5,
                "accuracy": 0.8,
                "false_positive_rate": 0.0,
                "false_negative_rate": 0.5,
                "auroc": 0.75,
                "average_precision": 0.83,
                "quality_gate": {"status": "smoke_only"},
            }
        ]
    }
    claim = {"claim_level": "L2", "claim_strength": {"level": "L2"}, "limitations": ["sample_count_below_100"]}
    security = {"version": "security-check-v1", "passed": True, "checks": [{"name": "web binds localhost by default", "passed": True}], "findings": []}
    source_eval = {"ready": False, "ready_blockers": ["need at least 2 AI source classes, found 0"], "evaluation_scope": {"resubstitution": False}}
    payloads = {
        "release": release,
        "scan": scan,
        "benchmark": benchmark,
        "claim": claim,
        "security": security,
        "source_eval": source_eval,
    }
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _lanes(value: object) -> dict[str, dict[str, object]]:
    return {str(item.get("lane", "")): item for item in object_rows(value)}


def _list(value: object) -> list[object]:
    return object_list(value)


def _mapping(value: object) -> dict[str, object]:
    return object_value(value)


def _float(value: object) -> float:
    return float(value) if isinstance(value, int | float | str) else 0.0


def _blocker_text(report: dict[str, object]) -> list[str]:
    return [str(item.get("blocker", "")) for item in object_rows(report.get("blockers"))]


if __name__ == "__main__":
    _ = unittest.main()
