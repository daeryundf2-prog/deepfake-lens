from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.tests.video_gap_fixtures import video_plan_and_eval
from deepfake_lens.video import build_video_detection_report, build_video_frame_manifest, build_video_frame_plan


class TestVideoGapClosure(unittest.TestCase):
    def test_existing_frame_directories_build_sample_only_video_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_frame_fixture(root)

            plan = build_video_frame_plan(root, output_root=root / "extracted", max_frames_per_video=2)
            manifest = build_video_frame_manifest(plan)

        self.assertEqual(plan["input_mode"], "existing_frame_directory")
        self.assertEqual(plan["claim_ceiling"], "sample-only")
        self.assertEqual(object_value(plan["sampling_policy"])["strategy"], "existing_frame_directory")
        self.assertEqual(plan["count"], 2)
        self.assertEqual(manifest["media"], "video-frames")
        self.assertEqual(object_value(manifest["summary"])["total"], 4)
        for record in object_list(manifest["records"]):
            row = object_value(record)
            self.assertEqual(row["media_type"], "video")
            self.assertEqual(row["split"], "held-out")
            self.assertEqual(row["source_dataset"], "video-frame-directory-fixture")
            self.assertTrue(str(row["sha256"]))
            self.assertTrue(str(row["citation_url"]).startswith("https://"))
            self.assertIn("original_container", row)
            self.assertIn("frame_extraction", row)
            self.assertIn("sampling_coverage", row)
            self.assertIn("clip_sha256", row)
            self.assertIn("label_metadata", row)

    def test_unsampled_frame_range_downgrades_video_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame_dir = root / "frames" / "clip"
            _write_png(frame_dir / "frame-000001.png", 240)
            plan: dict[str, object] = {
                "version": "video-frame-plan-v1",
                "root": str(root),
                "output_root": str(root / "frames"),
                "sample_every_seconds": 2.0,
                "max_frames_per_video": 1,
                "input_mode": "existing_frame_directory",
                "claim_ceiling": "sample-only",
                "items": [
                    {
                        "path": str(root / "clip.mp4"),
                        "label": "ai",
                        "split": "held-out",
                        "source": "fixture-video",
                        "generator": "sora",
                        "source_label": "sora-video-fixture",
                        "frame_dir": str(frame_dir),
                        "sampling_policy": {
                            "strategy": "existing_frame_directory",
                            "max_frames_per_video": 1,
                            "bounded": True,
                        },
                        "limitations": [],
                    }
                ],
            }
            eval_payload: dict[str, object] = {
                "threshold": 67,
                "threshold_source": "video_cli_threshold",
                "items": [
                    {
                        "path": str(frame_dir / "frame-000001.png"),
                        "label": "ai",
                        "split": "held-out",
                        "score": 90,
                        "predicted": "ai",
                        "correct": True,
                        "video_frame_index": 1,
                    }
                ],
            }

            report = build_video_detection_report(plan, eval_payload, threshold=67)

        video = object_value(object_list(report["videos"])[0])
        self.assertEqual(report["claim_ceiling"], "sample-only")
        self.assertEqual(video["claim_ceiling"], "sample-only")
        self.assertEqual(object_value(video["sampling_coverage"])["status"], "insufficient_for_full_video_proof")
        self.assertIn("sampled_frame_coverage_insufficient_for_full_video_proof", object_list(video["limitations"]))
        self.assertIn("frame_triage_only", object_list(report["limitations"]))

    def test_known_ai_below_threshold_is_not_reported_as_real_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame_dir = root / "frames" / "ai-clip"
            _write_png(frame_dir / "frame-000001.png", 240)
            _write_png(frame_dir / "frame-000002.png", 240)
            plan: dict[str, object] = {
                "version": "video-frame-plan-v1",
                "root": str(root),
                "output_root": str(root / "frames"),
                "sample_every_seconds": 2.0,
                "max_frames_per_video": 2,
                "input_mode": "existing_frame_directory",
                "claim_ceiling": "sample-only",
                "items": [
                    {
                        "path": str(root / "ai-clip"),
                        "label": "ai",
                        "split": "held-out",
                        "source": "fixture-video",
                        "generator": "sora",
                        "source_label": "sora-video-fixture",
                        "frame_dir": str(frame_dir),
                        "sampling_policy": {
                            "strategy": "existing_frame_directory",
                            "max_frames_per_video": 2,
                            "bounded": True,
                        },
                    }
                ],
            }
            eval_payload: dict[str, object] = {
                "threshold": 67,
                "threshold_source": "video_cli_threshold",
                "items": [
                    {"path": str(frame_dir / "frame-000001.png"), "label": "ai", "score": 0, "predicted": "real", "correct": False, "video_frame_index": 1},
                    {"path": str(frame_dir / "frame-000002.png"), "label": "ai", "score": 0, "predicted": "real", "correct": False, "video_frame_index": 2},
                ],
            }

            report = build_video_detection_report(plan, eval_payload, threshold=67)

        video = object_value(object_list(report["videos"])[0])
        self.assertEqual(video["predicted"], "real")
        self.assertEqual(video["evidence_class"], "known_ai_below_threshold")
        self.assertFalse(bool(video["correct"]))

    def test_video_benchmark_requires_positive_negative_video_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            positive_plan, positive_eval = video_plan_and_eval(root / "positive-only", [("ai-1", "ai"), ("ai-2", "ai")])
            balanced_labels = [(f"ai-{index}", "ai") for index in range(100)] + [(f"real-{index}", "real") for index in range(100)]
            balanced_plan, balanced_eval = video_plan_and_eval(root / "balanced", balanced_labels)

            positive_only = build_video_detection_report(positive_plan, positive_eval, threshold=67)
            balanced = build_video_detection_report(balanced_plan, balanced_eval, threshold=67)

        positive_benchmark = object_value(positive_only["heldout_video_benchmark"])
        balanced_benchmark = object_value(balanced["heldout_video_benchmark"])
        self.assertEqual(positive_benchmark["positive_video_count"], 2)
        self.assertEqual(positive_benchmark["negative_video_count"], 0)
        self.assertFalse(bool(positive_benchmark["binary_claim_allowed"]))
        self.assertIn("missing_negative_videos", object_list(positive_benchmark["blockers"]))
        self.assertEqual(positive_benchmark["claim_ceiling"], "sample-only")
        self.assertEqual(balanced["claim_ceiling"], "L3")
        self.assertEqual(balanced["positive_video_count"], 100)
        self.assertEqual(balanced["negative_video_count"], 100)
        self.assertEqual(balanced["frame_count"], 600)
        self.assertEqual(balanced_benchmark["claim_ceiling"], "L3")
        self.assertTrue(bool(object_value(balanced_benchmark["metric_eligibility"])["auroc"]))
        self.assertTrue(bool(object_value(balanced_benchmark["metric_eligibility"])["average_precision"]))
        self.assertTrue(bool(object_value(balanced_benchmark["metric_eligibility"])["false_positive_rate"]))
        self.assertTrue(bool(object_value(balanced_benchmark["metric_eligibility"])["false_negative_rate"]))
        self.assertEqual(object_value(balanced["frame_coverage"])["minimum_frames_per_video"], 3)
        self.assertIn("temporal_metrics", balanced)
        self.assertIn("metadata_lane", object_value(object_list(balanced["videos"])[0]))
        self.assertIn("audio_lip_sync_lane", object_value(object_list(balanced["videos"])[0]))
        self.assertIn("frame_pixel_lane", object_value(object_list(balanced["videos"])[0]))

    def test_video_binary_claim_is_blocked_when_sample_only_blockers_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            labels = [("ai-1", "ai"), ("ai-2", "ai"), ("real-1", "real"), ("real-2", "real")]
            plan, eval_payload = video_plan_and_eval(root / "small-balanced", labels)
            plan["input_mode"] = "existing_frame_directory"
            plan["claim_ceiling"] = "sample-only"

            report = build_video_detection_report(plan, eval_payload, threshold=67)

        benchmark = object_value(report["heldout_video_benchmark"])
        blockers = object_list(benchmark["blockers"])
        self.assertEqual(benchmark["positive_video_count"], 2)
        self.assertEqual(benchmark["negative_video_count"], 2)
        self.assertTrue(bool(benchmark["binary_metrics_computable"]))
        self.assertFalse(bool(benchmark["binary_claim_allowed"]))
        self.assertEqual(benchmark["claim_ceiling"], "sample-only")
        self.assertFalse(bool(report["binary_claim_allowed"]))
        self.assertIn("positive_video_count_below_100", blockers)
        self.assertIn("negative_video_count_below_100", blockers)
        self.assertIn("original_video_container_unavailable", blockers)

    def test_l4_video_claim_requires_500_positive_and_500_negative_videos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            l4_labels = [(f"ai-{index}", "ai") for index in range(500)] + [(f"real-{index}", "real") for index in range(500)]
            plan, eval_payload = video_plan_and_eval(root / "l4-balanced", l4_labels)

            report = build_video_detection_report(plan, eval_payload, threshold=67)

        benchmark = object_value(report["heldout_video_benchmark"])
        self.assertEqual(report["claim_ceiling"], "L4")
        self.assertEqual(benchmark["claim_ceiling"], "L4")
        self.assertEqual(benchmark["positive_video_count"], 500)
        self.assertEqual(benchmark["negative_video_count"], 500)
        l4_metrics = object_value(benchmark["l4_metrics"])
        self.assertEqual(l4_metrics["auroc"], 1.0)
        self.assertEqual(l4_metrics["average_precision"], 1.0)
        self.assertTrue(bool(benchmark["binary_claim_allowed"]))

    def test_temporal_clip_aggregation_flags_clip_when_all_frames_are_below_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame_dir = root / "held-out" / "ai" / "runway-clip"
            for index, value in enumerate((20, 90, 20, 90), start=1):
                _write_png(frame_dir / f"frame-{index:06d}.png", value)
            plan = build_video_frame_plan(root, output_root=root / "frames", sample_every_seconds=1.0, max_frames_per_video=4)
            eval_payload: dict[str, object] = {
                "threshold": 67,
                "threshold_source": "fixture_threshold",
                "items": [
                    {"path": str(frame_dir / f"frame-{index:06d}.png"), "label": "ai", "score": score, "video_frame_index": index}
                    for index, score in enumerate((10, 60, 10, 60), start=1)
                ],
            }

            report = build_video_detection_report(plan, eval_payload, threshold=67)

        video = object_value(object_list(report["videos"])[0])
        self.assertEqual(video["frame_score"], 60)
        self.assertLess(float(str(video["frame_score"])), 67.0)
        self.assertGreaterEqual(float(str(video["temporal_inconsistency_score"])), 67.0)
        self.assertGreaterEqual(float(str(video["clip_level_score"])), 67.0)
        self.assertEqual(video["predicted"], "ai")
        self.assertEqual(video["score_aggregation"], "max_frame_topk_mean_temporal_inconsistency")
        self.assertIn("frame_score_distribution", video)
        self.assertIn("top_k_frame_score", video)
        self.assertIn("mean_frame_score", video)
        self.assertEqual(object_value(video["frame_score_distribution"])["max"], 60)

    def test_video_sampling_policy_and_public_manifest_catalog_are_claim_bounded(self) -> None:
        from deepfake_lens.video_dataset_manifest_catalog import build_video_dataset_manifest_catalog

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_frame_fixture(root)
            plan = build_video_frame_plan(root, output_root=root / "frames", max_frames_per_video=3)

        policy = object_value(plan["sampling_policy"])
        self.assertEqual(policy["seed"], 1337)
        self.assertEqual(policy["coverage_strategy"], "start_mid_end_when_available")
        self.assertEqual(policy["min_sampled_frames"], 3)
        self.assertIn("unsampled_range_limitations", policy)

        catalog = build_video_dataset_manifest_catalog()
        catalog_rows = [object_value(row) for row in object_list(catalog["sources"])]
        by_key = {str(row["key"]): row for row in catalog_rows}
        for key in ("dfdc", "faceforensics-plus-plus", "deepfakebench", "genvidbench"):
            self.assertIn(key, by_key)
            self.assertIn(by_key[key]["availability"], {"manual-gated", "dry-run-only"})
            self.assertEqual(by_key[key]["media_type"], "video")
            self.assertEqual(by_key["genvidbench"]["manipulation_scope"], "generated-video")
            self.assertEqual(by_key["dfdc"]["manipulation_scope"], "face-swap-video")
            self.assertEqual(catalog["claim_ceiling_without_local_heldout"], "sample-only")

    def test_face_video_specialist_lane_is_separate_and_no_face_is_not_applicable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def item(name: str, label: str, score: int | None) -> dict[str, object]:
                face_regions = [] if score is None else [{"frame_index": 1, "score": score, "bbox": [1, 1, 6, 6]}]
                return {"path": str(root / name), "label": label, "split": "held-out", "source": "face-fixture", "generator": "face-swap" if label == "ai" else "camera", "source_label": "face-swap" if label == "ai" else "real-camera", "frame_dir": str(root / "frames" / name), "face_regions": face_regions}
            plan: dict[str, object] = {"version": "video-frame-plan-v1", "root": str(root), "output_root": str(root / "frames"), "input_mode": "existing_frame_directory", "claim_ceiling": "sample-only", "sample_every_seconds": 1.0, "items": [item("ai-face", "ai", 92), item("real-face", "real", 8), item("ai-no-face", "ai", None)]}
            eval_payload: dict[str, object] = {"threshold": 67, "threshold_source": "fixture", "items": [{"path": str(root / "frames" / name / "frame-000001.png"), "label": label, "score": 0, "video_frame_index": 1} for name, label in (("ai-face", "ai"), ("real-face", "real"), ("ai-no-face", "ai"))]}
            report = build_video_detection_report(plan, eval_payload, threshold=67)

        videos = [object_value(row) for row in object_list(report["videos"])]
        by_path = {Path(str(row["path"])).name: row for row in videos}
        no_face_lane = object_value(by_path["ai-no-face"]["face_manipulation_lane"])
        benchmark = object_value(report["face_video_benchmark"])
        self.assertEqual(no_face_lane["evidence_class"], "not_applicable")
        self.assertEqual(no_face_lane["predicted"], "not_applicable")
        self.assertEqual(benchmark["claim_ceiling"], "sample-only")
        self.assertEqual(object_value(benchmark["metric_delta"])["baseline_lane"], "video_frame_temporal_baseline")
        self.assertGreater(float(str(object_value(benchmark["metric_delta"])["recall_delta"])), 0.0)
        self.assertIn("face-swap", object_value(benchmark["manipulation_confusion"]))
        self.assertFalse(bool(benchmark["readiness_contribution_allowed"]))


def _write_frame_fixture(root: Path) -> None:
    for label, value in (("ai", 240), ("real", 8)):
        for index in range(2):
            _write_png(root / "held-out" / label / f"{label}-frame-{index + 1:06d}.png", value + index)


def _write_png(path: Path, value: int) -> None:
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    width = 8
    height = 8
    raw = b"".join(b"\x00" + bytes([value, value, value]) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    payload = b"\x89PNG\r\n\x1a\n"
    payload += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    payload += chunk(b"IDAT", zlib.compress(raw))
    payload += chunk(b"IEND", b"")
    _ = path.write_bytes(payload)


if __name__ == "__main__":
    _ = unittest.main()
