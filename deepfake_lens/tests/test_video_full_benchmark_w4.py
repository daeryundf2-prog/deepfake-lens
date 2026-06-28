from __future__ import annotations

import unittest

from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.video_full_benchmark import build_full_video_benchmark


class TestVideoFullBenchmarkW4(unittest.TestCase):
    def test_positive_only_avgen_like_report_is_capped_below_l3(self) -> None:
        # Given: three generated videos and no real-video negatives.
        video_report = _video_report([_video_row(f"avgen-{index}", "ai") for index in range(3)])
        timeline_report = _timeline_report([_timeline_row(f"avgen-{index}") for index in range(3)])

        # When: the full-video benchmark is built.
        report = build_full_video_benchmark(video_report, timeline_report=timeline_report)

        # Then: the report names the missing evidence instead of allowing L3.
        self.assertEqual(report["positive_video_count"], 3)
        self.assertEqual(report["negative_video_count"], 0)
        self.assertFalse(bool(report["binary_claim_allowed"]))
        self.assertLess(str(report["claim_level"]), "L3")
        blockers = object_list(report["blockers"])
        self.assertIn("missing_negative_videos", blockers)
        self.assertIn("positive_video_count_below_100", blockers)
        self.assertIn("negative_video_count_below_100", blockers)

    def test_complete_100_ai_100_real_video_report_can_produce_l3(self) -> None:
        # Given: a balanced full-video fixture with container evidence and metrics.
        rows = [_video_row(f"ai-{index}", "ai") for index in range(100)] + [_video_row(f"real-{index}", "real") for index in range(100)]
        timeline_rows = [_timeline_row(f"ai-{index}") for index in range(100)] + [_timeline_row(f"real-{index}") for index in range(100)]
        video_report = _video_report(rows, auroc=0.91, average_precision=0.92)
        timeline_report = _timeline_report(timeline_rows)

        # When: the full-video benchmark is built.
        report = build_full_video_benchmark(video_report, timeline_report=timeline_report)

        # Then: L3 is allowed with interval and codec evidence.
        self.assertEqual(report["claim_level"], "L3")
        self.assertTrue(bool(report["binary_claim_allowed"]))
        self.assertEqual(report["original_container_available_count"], 200)
        confidence_intervals = object_value(report["confidence_intervals"])
        self.assertIn("recall", confidence_intervals)
        self.assertIn("false_positive_rate", confidence_intervals)
        codec_breakdown = object_value(report["codec_breakdown"])
        self.assertEqual(codec_breakdown["unreadable_count"], 0)
        self.assertEqual(codec_breakdown["video_codecs"], {"h264": 200})
        self.assertEqual(codec_breakdown["audio_codecs"], {"aac": 200})

    def test_top_level_sample_only_ceiling_caps_balanced_report_below_l3(self) -> None:
        # Given: 100 AI and 100 real videos with good metrics and complete containers.
        rows = [_video_row(f"ai-{index}", "ai") for index in range(100)] + [_video_row(f"real-{index}", "real") for index in range(100)]
        timeline_rows = [_timeline_row(f"ai-{index}") for index in range(100)] + [_timeline_row(f"real-{index}") for index in range(100)]
        video_report = _video_report(rows, auroc=0.91, average_precision=0.92, claim_ceiling="sample-only")
        timeline_report = _timeline_report(timeline_rows)

        # When: the full-video benchmark is built.
        report = build_full_video_benchmark(video_report, timeline_report=timeline_report)

        # Then: the top-level sample-only ceiling blocks binary L3/L4 claims.
        self.assertLess(str(report["claim_level"]), "L3")
        self.assertFalse(bool(report["binary_claim_allowed"]))
        self.assertTrue(bool(report["sample_only"]))
        self.assertIn("sample_only", object_list(report["blockers"]))

    def test_missing_unreadable_container_metadata_caps_below_l3(self) -> None:
        # Given: good-looking frame scores but no readable original containers.
        rows = [_video_row(f"ai-{index}", "ai") for index in range(100)] + [_video_row(f"real-{index}", "real") for index in range(100)]
        timeline_rows = [_timeline_row(f"ai-{index}", available=False) for index in range(100)] + [
            _timeline_row(f"real-{index}", available=False) for index in range(100)
        ]
        video_report = _video_report(rows, auroc=0.91, average_precision=0.92)
        timeline_report = _timeline_report(timeline_rows)

        # When: the full-video benchmark is built.
        report = build_full_video_benchmark(video_report, timeline_report=timeline_report)

        # Then: missing containers block L3.
        self.assertLess(str(report["claim_level"]), "L3")
        self.assertFalse(bool(report["binary_claim_allowed"]))
        self.assertEqual(report["original_container_available_count"], 0)
        self.assertEqual(object_value(report["codec_breakdown"])["unreadable_count"], 200)
        self.assertIn("original_video_container_unavailable", object_list(report["blockers"]))

    def test_aggregation_profiles_include_required_variants(self) -> None:
        # Given: a small report with scores from multiple frames.
        video_report = _video_report([_video_row("ai-1", "ai", frame_count=2)])
        timeline_report = _timeline_report([_timeline_row("ai-1")])

        # When: the full-video benchmark is built.
        report = build_full_video_benchmark(video_report, timeline_report=timeline_report)

        # Then: all W4 aggregation profiles are represented.
        profiles = object_value(report["aggregation_profiles"])
        self.assertIn("max", profiles)
        self.assertIn("mean", profiles)
        self.assertIn("noisy_or", profiles)
        self.assertIn("temporal_consistency", profiles)
        self.assertIn("abstention", profiles)


def _video_report(
    rows: list[dict[str, object]],
    *,
    auroc: float = 0.9,
    average_precision: float = 0.9,
    claim_ceiling: str | None = None,
) -> dict[str, object]:
    report: dict[str, object] = {
        "version": "video-detection-report-v1",
        "videos": rows,
        "metrics": {
            "recall": 1.0,
            "false_positive_rate": 0.0,
            "auroc": auroc,
            "average_precision": average_precision,
        },
    }
    if claim_ceiling is not None:
        report["claim_ceiling"] = claim_ceiling
    return report


def _video_row(name: str, label: str, *, frame_count: int = 4) -> dict[str, object]:
    score = 91 if label == "ai" else 9
    return {
        "path": f"/fixture/{name}.mp4",
        "label": label,
        "score": score,
        "frame_score": score,
        "max_frame_score": score,
        "mean_frame_score": float(score),
        "temporal_inconsistency_score": 8,
        "clip_level_score": score,
        "predicted": "ai" if label == "ai" else "real",
        "correct": True,
        "frame_count": frame_count,
        "sampling_coverage": {
            "status": "complete_video_coverage",
            "sampled_frame_count": frame_count,
            "frame_triage_only": False,
        },
        "manipulation_category": "generated_video" if label == "ai" else "edited_real_video",
    }


def _timeline_report(rows: list[dict[str, object]]) -> dict[str, object]:
    return {"version": "video-timeline-forensics-v1", "videos": rows}


def _timeline_row(name: str, *, available: bool = True) -> dict[str, object]:
    return {
        "path": f"/fixture/{name}.mp4",
        "container_metadata": {"available": available},
        "media_timing": {
            "video_codecs": ["h264"] if available else [],
            "audio_codecs": ["aac"] if available else [],
        },
        "analysis_state": "container_metadata_available" if available else "container_metadata_unavailable",
    }
