from __future__ import annotations

import hashlib
import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from deepfake_lens.cli import main as cli_main
from deepfake_lens.json_types import object_list, object_value


class TestAudioAntiSpoofWave7(unittest.TestCase):
    def test_audio_manifest_builds_antispoof_condition_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            records = _write_audio_pack(root)
            manifest = root / "audio-manifest.json"
            _ = manifest.write_text(json.dumps({"records": records}, indent=2), encoding="utf-8")
            out = root / "audio-benchmark.json"

            exit_code = cli_main(["audio", str(root / "audio"), "--manifest", str(manifest), "--out", str(out)])
            raw_payload: object = json.loads(out.read_text(encoding="utf-8"))
            payload = object_value(raw_payload)

        summary = object_value(payload["manifest_summary"])
        benchmark = object_value(payload["anti_spoof_benchmark"])
        confusion = object_value(benchmark["confusion"])
        condition_metrics = object_value(benchmark["condition_metrics"])
        items = [object_value(item) for item in object_list(payload["items"])]
        spoof_item = next(row for row in items if row.get("ground_truth_label") == "spoof")
        manifest_row = object_value(spoof_item["audio_manifest"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(summary["version"], "audio-antispoof-manifest-v1")
        self.assertEqual(summary["matched_records"], 4)
        self.assertEqual(object_value(summary["label_counts"])["spoof"], 2)
        self.assertEqual(object_value(summary["label_counts"])["bonafide"], 2)
        self.assertEqual(summary["missing_required_field_count"], 0)
        self.assertEqual(benchmark["version"], "audio-anti-spoof-benchmark-v1")
        self.assertEqual(confusion["true_positive"], 2)
        self.assertEqual(confusion["true_negative"], 2)
        self.assertEqual(benchmark["false_positive_rate"], 0.0)
        self.assertEqual(benchmark["false_negative_rate"], 0.0)
        self.assertEqual(benchmark["equal_error_rate"], 0.0)
        self.assertEqual(object_value(benchmark["claim_gate"])["claim_ceiling"], "sample-only")
        for key in ("clean", "noisy", "replayed", "compressed", "short_clip"):
            self.assertIn(key, condition_metrics)
        self.assertEqual(spoof_item["ground_truth_label"], "spoof")
        self.assertEqual(manifest_row["language"], "en")
        self.assertEqual(manifest_row["tts_vocoder"], "hifigan")
        self.assertIn("calibrated_score", object_value(spoof_item["anti_spoof_model_profile"]))

    @unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg is required for video audio extraction")
    def test_extracted_video_audio_uses_same_manifest_lane(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "videos" / "sample.mp4"
            _write_video_with_audio(video)
            manifest = root / "video-audio-manifest.json"
            record = _manifest_record(root, video, label="bonafide", noise="clean", replay="none", codec="aac", duration=1.0)
            _ = manifest.write_text(json.dumps({"records": [record]}, indent=2), encoding="utf-8")
            out = root / "audio-from-video.json"

            exit_code = cli_main(
                [
                    "audio",
                    str(video),
                    "--extract-video-audio",
                    "--manifest",
                    str(manifest),
                    "--out",
                    str(out),
                    "--artifact-root",
                    str(root / "artifacts"),
                ]
            )
            raw_payload: object = json.loads(out.read_text(encoding="utf-8"))
            payload = object_value(raw_payload)

        summary = object_value(payload["manifest_summary"])
        benchmark = object_value(payload["anti_spoof_benchmark"])
        item = object_value(object_list(payload["items"])[0])
        self.assertEqual(exit_code, 0)
        self.assertEqual(summary["matched_records"], 1)
        self.assertEqual(item["ground_truth_label"], "bonafide")
        self.assertEqual(object_value(item["audio_manifest"])["source_media_type"], "video")
        self.assertEqual(object_value(benchmark["confusion"])["true_negative"], 1)
        compressed = object_value(object_value(benchmark["condition_metrics"])["compressed"])
        self.assertEqual(compressed["samples"], 1)


def _write_audio_pack(root: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    cases = (
        ("spoof", "audio/spoof/clean-hifi.wav", 660.0, 0.91, "clean", "none", "pcm_wav", 1.4),
        ("spoof", "audio/spoof/noisy-replay.wav", 770.0, 0.88, "babble", "replayed", "pcm_wav", 0.6),
        ("bonafide", "audio/bonafide/clean-real.wav", 220.0, 0.08, "clean", "none", "pcm_wav", 1.2),
        ("bonafide", "audio/bonafide/compressed-real.wav", 330.0, 0.11, "clean", "none", "mp3", 0.7),
    )
    for label, relative, frequency, score, noise, replay, codec, duration in cases:
        path = root / relative
        _write_wav(path, frequency=frequency, seconds=duration)
        _write_sidecar(path, score=score, label=label)
        rows.append(_manifest_record(root, path, label=label, noise=noise, replay=replay, codec=codec, duration=duration))
    return rows


def _manifest_record(root: Path, path: Path, *, label: str, noise: str, replay: str, codec: str, duration: float) -> dict[str, object]:
    return {
        "path": str(path.relative_to(root)),
        "media_type": "audio",
        "source_media_type": "video" if path.suffix.lower() == ".mp4" else "audio",
        "label": label,
        "split": "held-out",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source_dataset": "wave7-audio-fixture",
        "license": "internal-fixture-evaluation-only",
        "citation_url": "https://example.test/wave7-audio",
        "label_source": "fixture_manifest",
        "language": "en",
        "speaker_id": "speaker-a",
        "tts_model": "fixture-tts",
        "vocoder": "hifigan",
        "tts_vocoder": "hifigan",
        "codec_name": codec,
        "channels": 1,
        "sample_rate": 16_000,
        "noise_condition": noise,
        "replay_condition": replay,
        "segment_duration_seconds": duration,
    }


def _write_sidecar(path: Path, *, score: float, label: str) -> None:
    spoof_score = score
    payload = {"score": score, "label": label, "raw_scores": {"spoof": spoof_score, "bonafide": 1.0 - spoof_score}}
    _ = path.with_suffix(path.suffix + ".audio-model.json").write_text(json.dumps(payload), encoding="utf-8")


def _write_wav(path: Path, *, frequency: float, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 16_000
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        frames: list[bytes] = []
        for index in range(int(sample_rate * seconds)):
            sample = int(9000 * math.sin(2.0 * math.pi * frequency * index / sample_rate))
            frames.append(struct.pack("<h", sample))
        handle.writeframes(b"".join(frames))


def _write_video_with_audio(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=32x32:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1",
        "-shortest",
        str(path),
    ]
    _ = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)


if __name__ == "__main__":
    _ = unittest.main()
