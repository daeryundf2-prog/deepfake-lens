from __future__ import annotations

import hashlib
import json
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from deepfake_lens.audio import build_audio_analysis_report
from deepfake_lens.audio_model import analyze_audio_model
from deepfake_lens.cli import main as cli_main
from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.model_registry import build_audio_runtime_profile
from deepfake_lens.readiness import build_readiness_report


class TestAudioGapClosure(unittest.TestCase):
    def test_audio_report_marks_small_fixture_sample_only_with_codec_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_audio_fixture(root)

            report = build_audio_analysis_report(root / "audio", artifact_root=root / "artifacts", threshold=67)

        summary = object_value(report["summary"])
        sample_counts = object_value(summary["sample_counts"])
        codec_notes = object_value(summary["codec_notes"])
        self.assertEqual(report["claim_ceiling"], "sample-only")
        self.assertEqual(summary["claim_ceiling"], "sample-only")
        self.assertEqual(sample_counts["total"], 2)
        self.assertEqual(sample_counts["unsupported"], 0)
        codec_names = set(object_value(codec_notes["codecs"]))
        self.assertTrue({"pcm_wav", "pcm_s16le"} & codec_names)
        self.assertEqual(report["sample_counts"], sample_counts)
        for item in object_list(report["items"]):
            row = object_value(item)
            self.assertEqual(row["claim_ceiling"], "sample-only")
            self.assertIn("claim_ceiling", object_value(row["profile_evidence"]))

    def test_audio_benchmark_metrics_are_consumed_by_readiness_without_ready_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_audio_fixture(root)
            manifest = root / "audio-heldout.json"
            _write_manifest(root, manifest)
            benchmark = root / "audio-benchmark.json"
            exit_code = cli_main(
                [
                    "benchmark",
                    str(root),
                    "--pixel-modes",
                    "off",
                    "--manifest",
                    str(manifest),
                    "--validate-manifest",
                    "--split",
                    "heldout",
                    "--json-out",
                    str(benchmark),
                ]
            )
            paths = _write_readiness_evidence(root)

            report = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=benchmark,
            )
            raw_payload: object = json.loads(benchmark.read_text(encoding="utf-8"))
            benchmark_payload = object_value(raw_payload)

        row = object_value(object_list(benchmark_payload["rows"])[0])
        audio_summary = object_value(row["audio_summary"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(benchmark_payload["claim_ceiling"], "sample-only")
        self.assertEqual(audio_summary["samples"], 2)
        self.assertEqual(audio_summary["claim_ceiling"], "sample-only")
        self.assertIn("equal_error_rate", row)
        self.assertIn("spoof_metrics", row)
        self.assertTrue(row["threshold_operating_points"])
        self.assertEqual(report["decision"], "sample_only")
        self.assertFalse(report["multimodal_ready"])
        audio_lane = _lanes(report["working_lanes"])["audio triage"]
        self.assertEqual(audio_lane["samples"], 2)
        self.assertIn("audio evidence is sample-only", "\n".join(_blocker_text(report)))

    def test_audio_readiness_requires_heldout_counts_and_eer_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = _write_readiness_evidence(root)
            small_audio = _write_audio_antispoof_benchmark(root / "audio-small.json", positive=2, negative=2, equal_error_rate=0.0)
            l3_audio = _write_audio_antispoof_benchmark(root / "audio-l3.json", positive=100, negative=100, equal_error_rate=0.20)
            l4_audio = _write_audio_antispoof_benchmark(root / "audio-l4.json", positive=500, negative=500, equal_error_rate=0.15)

            small = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=small_audio,
            )
            l3 = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=l3_audio,
            )
            l4 = build_readiness_report(
                root,
                release_path=paths["release"],
                scan_path=paths["scan"],
                benchmark_path=paths["benchmark"],
                claim_policy_path=paths["claim"],
                security_path=paths["security"],
                source_eval_path=paths["source_eval"],
                audio_path=l4_audio,
            )

        small_audio_lane = object_value(object_value(small["modality_readiness"])["audio"])
        l3_audio_lane = object_value(object_value(l3["modality_readiness"])["audio"])
        l4_audio_lane = object_value(object_value(l4["modality_readiness"])["audio"])
        self.assertEqual(small_audio_lane["status"], "sample-only")
        self.assertEqual(small_audio_lane["samples"], 4)
        self.assertIn("positive_samples_below_100", str(small_audio_lane["evidence"]))
        self.assertEqual(l3_audio_lane["status"], "L3")
        self.assertEqual(l3_audio_lane["samples"], 200)
        self.assertEqual(l4_audio_lane["status"], "L4")
        self.assertEqual(l4_audio_lane["samples"], 1000)

    def test_missing_audio_model_dependency_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "sample.wav"
            _write_wav(audio)
            profile = root / "wavlm-profile.json"
            _ = profile.write_text(json.dumps(build_audio_runtime_profile("wavlm-deepfake-audio-forensics-hf")), encoding="utf-8")

            result = analyze_audio_model(audio, profile)

        self.assertIsNotNone(result)
        if result is None:
            self.fail("audio model result should fail closed, not return None")
        payload = result.to_json()
        self.assertFalse(payload["available"])
        self.assertEqual(payload["failure_code"], "optional_dependency_missing")
        self.assertEqual(payload["score"], 0)
        self.assertEqual(payload["confidence"], "unavailable")
        self.assertEqual(payload["claim_ceiling"], "unsupported")

    def test_audio_report_outputs_spoof_metrics_and_triage_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_audio_fixture(root)

            report = build_audio_analysis_report(root / "audio", artifact_root=root / "artifacts", threshold=67)

        metric_output = object_value(report.get("metric_output"))
        summary = object_value(report["summary"])
        self.assertEqual(report["evidence_scope"], "speech spoof/deepfake triage")
        self.assertEqual(metric_output["version"], "audio-spoof-metric-output-v1")
        self.assertIn("equal_error_rate", metric_output)
        self.assertIn("false_positive_rate", metric_output)
        self.assertIn("false_negative_rate", metric_output)
        self.assertIn("confusion", metric_output)
        self.assertTrue(object_value(metric_output["codec_channel_breakdown"]))
        claim_gate = object_value(metric_output["claim_gate"])
        self.assertEqual(claim_gate["claim_ceiling"], "sample-only")
        self.assertEqual(summary["metric_output"], metric_output)

    def test_asvspoof_manifest_catalog_keeps_optional_profiles_fail_closed(self) -> None:
        from deepfake_lens.audio_manifest_support import build_audio_spoof_manifest_catalog

        catalog = build_audio_spoof_manifest_catalog()

        sources = {str(object_value(item)["dataset_id"]): object_value(item) for item in object_list(catalog["sources"])}
        self.assertIn("asvspoof-2021-df", sources)
        asvspoof = sources["asvspoof-2021-df"]
        self.assertIn("spoof", object_list(asvspoof["accepted_labels"]))
        self.assertIn("bonafide", object_list(asvspoof["accepted_labels"]))
        self.assertIn("codec_name", object_list(asvspoof["required_metadata_fields"]))
        self.assertIn("channels", object_list(asvspoof["required_metadata_fields"]))
        self.assertIn("split", object_list(asvspoof["required_metadata_fields"]))
        self.assertEqual(catalog["claim_ceiling_without_local_heldout"], "sample-only")
        for profile in object_list(catalog["optional_model_profiles"]):
            row = object_value(profile)
            self.assertFalse(row["score_contribution_allowed"])
            self.assertIn(row["fail_closed_status"], {"unsupported", "unavailable"})

    def test_asvspoof_dataset_name_does_not_override_bonafide_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "audio" / "held-out" / "spoof" / "asvspoof-spoof.wav"
            real = root / "audio" / "held-out" / "bonafide" / "asvspoof-bonafide.wav"
            _write_labeled_wav(fake, frequency=660.0, score=0.91, label="spoof")
            _write_labeled_wav(real, frequency=220.0, score=0.08, label="bonafide")

            report = build_audio_analysis_report(root / "audio", artifact_root=root / "artifacts", threshold=67)

        classes = [str(object_value(item).get("evidence_class")) for item in object_list(report["items"])]
        metric_output = object_value(report["metric_output"])
        self.assertIn("replay_spoof", classes)
        self.assertIn("bonafide_or_inconclusive", classes)
        self.assertEqual(metric_output["equal_error_rate"], 0.0)


def _write_audio_fixture(root: Path) -> None:
    fake = root / "audio" / "held-out" / "ai" / "elevenlabs-generated.wav"
    real = root / "audio" / "held-out" / "real" / "bonafide-clean.wav"
    _write_labeled_wav(fake, frequency=660.0, score=0.91, label="generated speech")
    _write_labeled_wav(real, frequency=220.0, score=0.08, label="bonafide")


def _write_labeled_wav(path: Path, *, frequency: float, score: float, label: str) -> None:
    _write_wav(path, frequency=frequency)
    spoof_score = score
    bonafide_score = 1.0 - spoof_score
    _ = path.with_suffix(path.suffix + ".audio-model.json").write_text(
        json.dumps({"score": score, "label": label, "raw_scores": {"spoof": spoof_score, "bonafide": bonafide_score}}),
        encoding="utf-8",
    )


def _write_manifest(root: Path, manifest: Path) -> None:
    records: list[dict[str, object]] = []
    for label, path, source_label in (
        ("ai", root / "audio" / "held-out" / "ai" / "elevenlabs-generated.wav", "elevenlabs-fixture"),
        ("real", root / "audio" / "held-out" / "real" / "bonafide-clean.wav", "real-speaker"),
    ):
        records.append(
            {
                "path": str(path.relative_to(root)),
                "media_type": "audio",
                "label": label,
                "split": "held-out",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "source_label": source_label,
                "source_dataset": "task9-audio-fixture",
                "license": "internal-fixture-evaluation-only",
                "citation_url": "https://example.test/task9-audio",
                "label_source": "official_manifest",
            }
        )
    _ = manifest.write_text(json.dumps({"records": records}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_audio_antispoof_benchmark(path: Path, *, positive: int, negative: int, equal_error_rate: float) -> Path:
    payload: dict[str, object] = {
        "version": "audio-heldout-fixture-v1",
        "anti_spoof_benchmark": {
            "version": "audio-anti-spoof-benchmark-v1",
            "samples": positive + negative,
            "positive": positive,
            "negative": negative,
            "equal_error_rate": equal_error_rate,
            "claim_gate": {
                "claim_ceiling": "fixture-only",
                "L3_requirements": {"spoof": 100, "bonafide": 100, "max_equal_error_rate": 0.20},
                "L4_requirements": {"spoof": 500, "bonafide": 500, "max_equal_error_rate": 0.15},
            },
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _write_readiness_evidence(root: Path) -> dict[str, Path]:
    artifacts = root / "readiness"
    artifacts.mkdir()
    payloads: dict[str, dict[str, object]] = {
        "release": {
            "version": "deepfake-lens-release-check-v1",
            "status": "sample_ready",
            "ready": False,
            "sample_ready": True,
            "ready_for_docs": True,
            "ready_for_security_privacy": True,
            "ready_for_evidence_release": True,
            "release_blockers": [],
            "full_release_limitations": ["full release requires claimable held-out evidence"],
        },
        "scan": {"summary": {"total": 2, "analyzed": 2}, "items": [{"kind": "audio"}, {"kind": "audio"}]},
        "benchmark": {"rows": [{"samples": 5, "quality_gate": {"status": "smoke_only"}, "false_negative_rate": 0.5}]},
        "claim": {"claim_level": "L2", "claim_strength": {"level": "L2"}},
        "security": {"passed": True, "findings": []},
        "source_eval": {"ready": False, "ready_blockers": ["source attribution not evaluated"]},
    }
    paths = {name: artifacts / f"{name}.json" for name in payloads}
    for name, payload in payloads.items():
        _ = paths[name].write_text(json.dumps(payload), encoding="utf-8")
    return paths


def _write_wav(path: Path, *, frequency: float = 440.0, seconds: float = 0.35) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 16_000
    frame_count = int(sample_rate * seconds)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        frames: list[bytes] = []
        for index in range(frame_count):
            sample = int(9500 * math.sin(2.0 * math.pi * frequency * index / sample_rate))
            frames.append(struct.pack("<h", sample))
        handle.writeframes(b"".join(frames))


def _lanes(value: object) -> dict[str, dict[str, object]]:
    lanes: dict[str, dict[str, object]] = {}
    for item in object_list(value):
        row = object_value(item)
        lanes[str(row.get("lane", ""))] = row
    return lanes


def _blocker_text(report: dict[str, object]) -> list[str]:
    return [str(object_value(item).get("blocker", "")) for item in object_list(report.get("blockers"))]


if __name__ == "__main__":
    _ = unittest.main()
