from __future__ import annotations

import math
import struct
import tempfile
import unittest
import wave
import zlib
from pathlib import Path

from deepfake_lens.audio import analyze_audio_file, analyze_audio_signal
from deepfake_lens.benchmark import run_benchmark, write_benchmark_markdown
from deepfake_lens.core import scan_directory
from deepfake_lens.perf import run_performance_check, run_performance_matrix, write_performance_markdown
from deepfake_lens.video import build_video_frame_plan


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + kind + data + checksum.to_bytes(4, "big")


def _png() -> bytes:
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    raw = b"\x00\x00\x80\xff"
    return header + ihdr + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _write_wav(path: Path, *, seconds: float, sample_rate: int = 8_000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(seconds * sample_rate)
    frames = bytearray()
    for index in range(frame_count):
        value = int(0.20 * 32767 * math.sin(2 * math.pi * 440.0 * index / sample_rate))
        frames.extend(struct.pack("<h", value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise AssertionError(f"expected list, got {type(value).__name__}")
    return value


def _float(value: object) -> float:
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        return float(value)
    raise AssertionError(f"expected numeric value, got {type(value).__name__}")


class PerformanceTask16Test(unittest.TestCase):
    def test_scan_timeout_policy_marks_each_file_and_perf_reports_timeouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "case"
            case.mkdir()
            (case / "one.txt").write_text("ordinary note", encoding="utf-8")
            (case / "two.txt").write_text("ordinary note", encoding="utf-8")

            summary, items = scan_directory(case, recursive=True, workers=2, per_file_timeout_seconds=0.0)
            perf = run_performance_check(case, recursive=True, workers=2, per_file_timeout_seconds=0.0)

            self.assertEqual(summary.total, 2)
            self.assertEqual(summary.unsupported_or_failed, 2)
            self.assertEqual({item.status for item in items}, {"timeout_review_needed"})
            self.assertEqual(perf["timeout_count"], 2)
            self.assertEqual(perf["skipped_count"], 0)
            self.assertGreater(_float(perf["files_per_second"]), 0.0)

    def test_perf_reports_skips_and_media_duration_rate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "voice.wav"
            _write_wav(audio, seconds=0.5)
            (root / "note.txt").write_text("ordinary note", encoding="utf-8")
            large = root / "large.bin"
            large.write_bytes(b"x" * (audio.stat().st_size + 128))

            perf = run_performance_check(root, recursive=True, max_file_bytes=audio.stat().st_size + 1)

            self.assertEqual(perf["timeout_count"], 0)
            self.assertEqual(perf["skipped_count"], 1)
            self.assertGreaterEqual(_float(perf["media_duration_seconds"]), 0.45)
            self.assertGreater(_float(perf["media_duration_per_second"]), 0.0)

    def test_performance_matrix_markdown_includes_task16_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sample.txt").write_text("ordinary note", encoding="utf-8")
            matrix = run_performance_matrix(
                root,
                recursive=True,
                pixel_modes=["off"],
                workers=[1],
                max_files=10,
                runs=1,
            )
            out = root / "perf.md"

            write_performance_markdown(out, matrix)

            markdown = out.read_text(encoding="utf-8")
            self.assertIn("media duration/sec", markdown)
            self.assertIn("timeouts", markdown)
            self.assertIn("skipped", markdown)

    def test_benchmark_rows_and_markdown_report_throughput_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "test" / "fake" / "generated.png"
            real = root / "test" / "real" / "camera.png"
            fake.parent.mkdir(parents=True)
            real.parent.mkdir(parents=True)
            fake.write_bytes(_png())
            real.write_bytes(_png())
            benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[None], max_files=2)
            row = _mapping(_list(benchmark["rows"])[0])
            out = root / "benchmark.md"

            write_benchmark_markdown(out, benchmark)

            self.assertGreater(_float(row["files_per_second"]), 0.0)
            self.assertIn("media_duration_per_second", row)
            self.assertEqual(row["timeout_count"], 0)
            self.assertEqual(row["skipped_count"], 0)
            self.assertIn("files/sec", out.read_text(encoding="utf-8"))

    def test_video_frame_plan_records_explicit_frame_bound(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "clip.mp4"
            video.write_bytes(b"not a real video")

            plan = build_video_frame_plan(root, output_root=root / "frames", max_frames_per_video=3)
            item = _mapping(_list(plan["items"])[0])
            policy = _mapping(item["sampling_policy"])
            command = [str(value) for value in _list(item["ffmpeg_command"])]

            self.assertTrue(policy["bounded"])
            self.assertEqual(policy["max_frames_per_video"], 3)
            self.assertIn("-frames:v", command)
            self.assertIn("3", command)

    def test_audio_file_exposes_duration_guardrail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "long.wav"
            _write_wav(audio, seconds=1.0)

            signal = analyze_audio_signal(audio, max_analysis_seconds=0.25)
            result = analyze_audio_file(audio, max_analysis_seconds=0.25)
            result_signal = _mapping(result["signal"])

            self.assertGreaterEqual(signal.duration_seconds, 0.99)
            self.assertLessEqual(signal.analyzed_duration_seconds, 0.26)
            self.assertLess(signal.analyzed_frame_count, signal.frame_count)
            self.assertLessEqual(_float(result_signal["analyzed_duration_seconds"]), 0.26)
            self.assertTrue(any("0.25s" in str(item) for item in _list(result["limitations"])))


if __name__ == "__main__":
    unittest.main()
