from __future__ import annotations

import json
import math
import struct
import tempfile
import unittest
import wave
import zlib
from pathlib import Path

from deepfake_lens.core import scan_directory, scan_to_json
from deepfake_lens.w11_acceptance import JSONValue, build_batch_smoke_summary


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + kind + data + checksum.to_bytes(4, "big")


def _png() -> bytes:
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    raw = b"\x00\x00\x80\xff"
    return header + ihdr + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _write_wav(path: Path) -> None:
    sample_rate = 8_000
    frames = bytearray()
    for index in range(sample_rate // 20):
        value = int(0.1 * 32767 * math.sin(2 * math.pi * 220.0 * index / sample_rate))
        frames.extend(struct.pack("<h", value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))


def _build_batch(root: Path) -> None:
    for index in range(40):
        (root / f"image-{index:02d}.png").write_bytes(_png())
    for index in range(20):
        _write_wav(root / f"audio-{index:02d}.wav")
    for index in range(20):
        (root / f"video-{index:02d}.mp4").write_bytes(b"not a real mp4, but isolated")
    for index in range(10):
        (root / f"note-{index:02d}.txt").write_text("ordinary local note", encoding="utf-8")
    for index in range(9):
        (root / f"unsupported-{index:02d}.bin").write_bytes(b"unsupported local bytes")
    (root / "oversize.bin").write_bytes(b"x" * 4096)


def _mapping(value: JSONValue) -> dict[str, JSONValue]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


class LargeFolderW11AcceptanceTest(unittest.TestCase):
    def test_100_file_batch_rerun_reuses_cache_and_isolates_guardrail_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = root / "batch"
            batch.mkdir()
            _build_batch(batch)
            cache = root / "scan-cache.json"
            progress = root / "progress.jsonl"
            first_report = root / "first.json"
            second_report = root / "second.json"

            first_summary, first_items = scan_directory(
                batch,
                recursive=True,
                cache_path=cache,
                progress_path=progress,
                workers=2,
                max_files=100,
                max_file_bytes=2048,
                per_file_timeout_seconds=4.0,
                audio_max_analysis_seconds=0.05,
            )
            first_report.write_text(json.dumps(scan_to_json(first_summary, first_items), ensure_ascii=False), encoding="utf-8")

            second_summary, second_items = scan_directory(
                batch,
                recursive=True,
                cache_path=cache,
                progress_path=progress,
                workers=2,
                max_files=100,
                max_file_bytes=2048,
                per_file_timeout_seconds=4.0,
                audio_max_analysis_seconds=0.05,
            )
            second_report.write_text(json.dumps(scan_to_json(second_summary, second_items), ensure_ascii=False), encoding="utf-8")
            smoke = build_batch_smoke_summary(
                first_report=first_report,
                second_report=second_report,
                progress_jsonl=progress,
                cache_path=cache,
                guardrails={"max_files": 100, "max_file_bytes": 2048, "workers": 2, "per_file_timeout_seconds": 4.0},
            )
            status_counts = _mapping(smoke["status_counts"])
            progress_events = _mapping(smoke["progress_events"])

        self.assertEqual(smoke["file_count"], 100)
        self.assertEqual(smoke["rerun_cached"], 99)
        self.assertEqual(status_counts["unsupported"], 9)
        self.assertEqual(status_counts["skipped"], 1)
        self.assertEqual(progress_events["start"], 2)
        self.assertEqual(progress_events["item"], 200)
        self.assertEqual(progress_events["finish"], 2)


if __name__ == "__main__":
    unittest.main()
