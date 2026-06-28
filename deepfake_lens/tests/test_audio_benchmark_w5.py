from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.audio_benchmark_w5 import (
    JsonDict,
    JsonMap,
    JsonValue,
    build_audio_benchmark_w5,
    render_audio_robustness_markdown,
    write_audio_benchmark_w5,
)


class TestAudioBenchmarkW5(unittest.TestCase):
    def test_audio_lanes_stay_separate_and_single_lane_controls_claim(self) -> None:
        rows = [
            *_rows("direct_audio", "spoof", 500, 0.91, "asvspoof", "mp3", "en", "mp3"),
            *_rows("direct_audio", "bonafide", 500, 0.09, "asvspoof", "aac", "en", "aac"),
            *_rows("video_extracted_audio", "spoof", 60, 0.93, "fakeavceleb", "aac", "ko", "noise"),
            *_rows("video_extracted_audio", "bonafide", 60, 0.08, "fakeavceleb", "aac", "ko", "resampling"),
        ]

        report = build_audio_benchmark_w5(rows)

        lanes = _dict(report["lanes"])
        direct_gate = _dict(_dict(lanes["direct_audio"])["claim_gate"])
        video_gate = _dict(_dict(lanes["video_extracted_audio"])["claim_gate"])
        combined_gate = _dict(_dict(report["claim_gate"])["combined"])
        self.assertEqual(direct_gate["claim_ceiling"], "L4")
        self.assertEqual(video_gate["claim_ceiling"], "sample-only")
        self.assertEqual(combined_gate["claim_ceiling"], "not_claimable")
        self.assertEqual(_dict(_dict(lanes["direct_audio"])["sample_counts"])["spoof"], 500)
        self.assertIn("auroc", _dict(lanes["direct_audio"]))
        self.assertIn("average_precision", _dict(lanes["direct_audio"]))
        self.assertIn("threshold_profile", _dict(lanes["direct_audio"]))
        self.assertIn("mp3", _dict(_dict(lanes["direct_audio"])["codec_breakdown"]))
        self.assertIn("en", _dict(_dict(lanes["direct_audio"])["language_breakdown"]))
        self.assertIn("asvspoof", _dict(_dict(lanes["direct_audio"])["source_dataset_breakdown"]))
        self.assertIn("mp3", _dict(_dict(lanes["direct_audio"])["robustness_breakdown"]))

    def test_audio_benchmark_fails_closed_for_invalid_or_tiny_inputs(self) -> None:
        cases: list[list[JsonMap]] = [
            [_row("direct_audio", "spoof", 0.9, "asvspoof", "mp3", "en", "mp3")],
            [_row("direct_audio", "bonafide", 0.1, "asvspoof", "mp3", "en", "mp3")],
            [
                _row("direct_audio", "spoof", 0.9, "asvspoof", "mp3", "en", "mp3"),
                _row("direct_audio", "bonafide", 0.1, "asvspoof", "mp3", "en", "mp3"),
            ],
            [{"score": "not-a-number", "ground_truth_label": "spoof"}],
            [{"score": 0.9, "audio_manifest": {"source_media_type": "audio"}}],
        ]

        for rows in cases:
            with self.subTest(rows=rows):
                report = build_audio_benchmark_w5(rows)
                gate = _dict(report["claim_gate"])
                self.assertNotIn(gate["best_lane_claim"], {"L3", "L4"})
                self.assertIn("missing_or_insufficient_lane_metrics", _list(gate["blockers"]))

    def test_l4_boundary_uses_audio_readiness_threshold_and_records_direct_counts(self) -> None:
        rows = [
            *_rows("direct_audio", "spoof", 425, 0.91, "asvspoof", "mp3", "en", "mp3"),
            *_rows("direct_audio", "spoof", 75, 0.09, "asvspoof", "mp3", "en", "mp3"),
            *_rows("direct_audio", "bonafide", 425, 0.09, "asvspoof", "aac", "en", "aac"),
            *_rows("direct_audio", "bonafide", 75, 0.91, "asvspoof", "aac", "en", "aac"),
            *_rows("video_extracted_audio", "spoof", 500, 0.99, "video", "aac", "en", "resampling"),
            *_rows("video_extracted_audio", "bonafide", 500, 0.01, "video", "aac", "en", "resampling"),
        ]

        report = build_audio_benchmark_w5(rows)

        direct = _dict(_dict(report["lanes"])["direct_audio"])
        direct_counts = _dict(direct["sample_counts"])
        direct_gate = _dict(direct["claim_gate"])
        self.assertEqual(direct["claim_ceiling"], "L4")
        self.assertEqual(direct_counts["spoof"], 500)
        self.assertEqual(direct_counts["bonafide"], 500)
        self.assertEqual(direct["spoof_samples"], 500)
        self.assertEqual(direct["bonafide_samples"], 500)
        self.assertEqual(direct["equal_error_rate"], 0.15)
        requirements = _dict(direct_gate["requirements"])
        self.assertEqual(_dict(requirements["L4"])["max_eer"], 0.15)
        self.assertEqual(_dict(report["claim_gate"])["best_lane_claim"], "L4")

    def test_video_extracted_audio_cannot_raise_direct_audio_claim_gate(self) -> None:
        rows = [
            *_rows("direct_audio", "spoof", 1, 0.99, "asvspoof", "mp3", "en", "mp3"),
            *_rows("direct_audio", "bonafide", 1, 0.01, "asvspoof", "aac", "en", "aac"),
            *_rows("video_extracted_audio", "spoof", 500, 0.99, "video", "aac", "en", "resampling"),
            *_rows("video_extracted_audio", "bonafide", 500, 0.01, "video", "aac", "en", "resampling"),
        ]

        report = build_audio_benchmark_w5(rows)

        lanes = _dict(report["lanes"])
        direct_gate = _dict(_dict(lanes["direct_audio"])["claim_gate"])
        video_gate = _dict(_dict(lanes["video_extracted_audio"])["claim_gate"])
        top_gate = _dict(report["claim_gate"])
        self.assertEqual(direct_gate["claim_ceiling"], "sample-only")
        self.assertEqual(video_gate["claim_ceiling"], "L4")
        self.assertEqual(top_gate["best_lane_claim"], "sample-only")
        self.assertIn("missing_or_insufficient_lane_metrics", _list(top_gate["blockers"]))

    def test_audio_benchmark_writes_canonical_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows_path = root / "rows.json"
            benchmark_path = root / "audio-benchmark.json"
            markdown_path = root / "audio-robustness.md"
            rows = [
                *_rows("direct_audio", "spoof", 3, 0.9, "wavefake", "mp3", "en", "phone_band"),
                *_rows("direct_audio", "bonafide", 3, 0.1, "wavefake", "pcm_wav", "en", "mono_stereo"),
            ]
            _ = rows_path.write_text(json.dumps({"rows": rows}), encoding="utf-8")

            write_audio_benchmark_w5(rows_path, benchmark_path, markdown_path)
            report = _dict(json.loads(benchmark_path.read_text(encoding="utf-8")))
            markdown = markdown_path.read_text(encoding="utf-8")

        self.assertEqual(report["version"], "deepfake-lens-audio-benchmark-w5-v1")
        self.assertIn("## Lane: direct_audio", markdown)
        self.assertIn("phone_band", markdown)
        self.assertEqual(markdown, render_audio_robustness_markdown(report))


def _rows(
    lane: str,
    label: str,
    count: int,
    score: float,
    source_dataset: str,
    codec: str,
    language: str,
    robustness: str,
) -> list[JsonMap]:
    return [_row(lane, label, score, source_dataset, codec, language, robustness) for _ in range(count)]


def _row(
    lane: str,
    label: str,
    score: float,
    source_dataset: str,
    codec: str,
    language: str,
    robustness: str,
) -> JsonDict:
    return {
        "score": score,
        "ground_truth_label": label,
        "source_dataset": source_dataset,
        "lane": lane,
        "audio_manifest": {
            "source_media_type": "video" if lane == "video_extracted_audio" else "audio",
            "codec_name": codec,
            "channels": 1,
            "language": language,
            "robustness_condition": robustness,
        },
    }


def _dict(value: JsonValue) -> JsonMap:
    if not isinstance(value, dict):
        raise TypeError(value)
    return value


def _list(value: JsonValue) -> list[JsonValue]:
    if not isinstance(value, list):
        raise TypeError(value)
    return value


if __name__ == "__main__":
    _ = unittest.main()
