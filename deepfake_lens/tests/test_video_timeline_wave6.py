from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import object_list, object_value


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg and ffprobe are required")
class VideoTimelineWave6Test(unittest.TestCase):
    def test_video_cli_writes_original_container_timeline_forensics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = root / "pack"
            clip = pack / "held-out" / "real" / "truepic-style" / "truepic-20230212-zoetrope.mp4"
            _write_mp4(clip)
            timeline_out = root / "timeline-forensics.json"
            video_report_out = root / "video-report.json"
            temporal_out = root / "video-temporal.json"

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "video",
                    str(pack),
                    "--out",
                    str(root / "video-plan.json"),
                    "--frame-root",
                    str(root / "frames"),
                    "--extract",
                    "--manifest-out",
                    str(root / "video-frame-manifest.json"),
                    "--eval-out",
                    str(root / "video-frame-eval.json"),
                    "--video-report-out",
                    str(video_report_out),
                    "--temporal-out",
                    str(temporal_out),
                    "--timeline-forensics-out",
                    str(timeline_out),
                    "--pixel",
                    "off",
                    "--threshold",
                    "67",
                    "--max-frames-per-video",
                    "2",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            timeline = json.loads(timeline_out.read_text(encoding="utf-8"))
            video_report = json.loads(video_report_out.read_text(encoding="utf-8"))

        row = object_value(object_list(timeline["videos"])[0])
        media_timing = object_value(row["media_timing"])
        container = object_value(row["container_metadata"])
        report_row = object_value(object_list(video_report["videos"])[0])
        self.assertEqual(timeline["version"], "video-timeline-forensics-v1")
        self.assertEqual(timeline["input_mode"], "video_file")
        self.assertEqual(row["fixture_style"], "truepic-20230212-zoetrope")
        self.assertEqual(len(str(row["clip_sha256"])), 64)
        self.assertTrue(bool(container["available"]))
        self.assertGreaterEqual(int(str(media_timing["video_stream_count"])), 1)
        self.assertGreaterEqual(int(str(media_timing["audio_stream_count"])), 1)
        self.assertIn("audio_video_duration_mismatch_seconds", media_timing)
        self.assertIn("timeline_consistency", row)
        self.assertIn("software_traces", row)
        self.assertIn("sampled_coverage", row)
        self.assertIn("unsampled_range_limitations", row)
        self.assertNotEqual(report_row["predicted"], "unsupported")
        self.assertTrue(object_list(report_row["frame_hashes"]))
        self.assertTrue(bool(object_value(report_row["metadata"])["available"]))


def _write_mp4(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=32x32:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-metadata",
            "creation_time=2023-02-12T00:00:00Z",
            "-c:v",
            "mpeg4",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr)
