from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.hard_regression_report import build_hard_regression_report


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected row list, got {type(value).__name__}")
    return [_mapping(item) for item in value]


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"expected string list, got {type(value).__name__}")
    return [item for item in value if isinstance(item, str)]


def _int_value(value: object) -> int:
    if not isinstance(value, int):
        raise AssertionError(f"expected int, got {type(value).__name__}")
    return value


class HardRegressionWave11Test(unittest.TestCase):
    def test_report_keeps_class_specific_blockers_and_trace_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_path = root / "jpeg-q75.png"
            video_path = root / "scene-miss.mp4"
            audio_path = root / "room-replay.wav"
            source_path = root / "source-misattr.png"
            ood_path = root / "open-set.png"
            provenance_path = root / "timeline-conflict"
            for path in (image_path, video_path, audio_path, source_path, ood_path, provenance_path):
                path.write_bytes(path.name.encode())
            eval_path = root / "previous-eval.json"
            source_eval_path = root / "source-eval.json"
            current_eval_path = root / "current-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "case_summary": {
                            "false_negatives": [
                                {
                                    "path": str(image_path),
                                    "label": "ai",
                                    "predicted": "real",
                                    "score": 17,
                                    "generator": "midjourney",
                                    "source_citation": "https://example.test/image-hard",
                                    "transform_history": ["jpeg_q75"],
                                },
                                {
                                    "path": str(video_path),
                                    "label": "ai",
                                    "predicted": "real",
                                    "score": 12,
                                    "failure_class": "scene_miss",
                                    "source_citation": "https://example.test/video-hard",
                                },
                                {
                                    "path": str(audio_path),
                                    "label": "spoof",
                                    "predicted": "bonafide",
                                    "score": 9,
                                    "failure_class": "audio_replay_miss",
                                    "source_citation": "https://example.test/audio-hard",
                                    "transform_history": ["room_replay"],
                                },
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            source_eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(source_path),
                                "expected": "flux",
                                "predicted": "ideogram",
                                "correct": False,
                                "confidence": 0.81,
                                "source_citation": "https://example.test/source-hard",
                            },
                            {
                                "path": str(ood_path),
                                "expected": "unknown_open_set",
                                "predicted": "midjourney",
                                "correct": False,
                                "confidence": 0.76,
                                "failure_class": "ood_abstention_miss",
                                "source_citation": "https://example.test/ood-hard",
                            },
                            {
                                "path": str(provenance_path),
                                "expected": "provenance_verified",
                                "predicted": "detector_ai",
                                "unknown": True,
                                "confidence": 0.0,
                                "failure_class": "provenance_conflict",
                                "source_citation": "https://example.test/provenance-hard",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            current_eval_path.write_text(
                json.dumps({"items": [{"path": str(image_path), "label": "ai", "predicted": "ai", "score": 91}]}),
                encoding="utf-8",
            )

            report = build_hard_regression_report(
                eval_paths=[eval_path],
                source_eval_paths=[source_eval_path],
                current_eval_path=current_eval_path,
                label_source="wave11-public-review",
                license_name="CC-BY-4.0",
                source_permission="redistribution_allowed",
            )

        release_gate = _mapping(report["release_gate"])
        blockers = _strings(release_gate["blockers"])
        self.assertEqual(release_gate["status"], "blocked")
        self.assertIn("hard_regression_open:audio_replay_miss", blockers)
        self.assertIn("hard_regression_open:ood_abstention_miss", blockers)
        self.assertIn("hard_regression_open:provenance_conflict", blockers)
        self.assertIn("hard_regression_open:source_false_attribution", blockers)
        self.assertIn("hard_regression_open:video_scene_miss", blockers)

        manifest = _mapping(report["hard_example_manifest"])
        items = _rows(manifest["items"])
        self.assertTrue(all(item["file_sha256"] for item in items))
        self.assertTrue(all(item["source_citation"] for item in items))
        self.assertTrue(all(_rows(item["transform_history"]) for item in items))
        self.assertTrue(all(item["failure_reason"] for item in items))
        self.assertTrue(all(item["hard_class"] for item in items))

        robustness = _mapping(report["robustness_transform_plan"])
        transforms = _mapping(robustness["transforms_by_media_type"])
        self.assertIn("image", transforms)
        self.assertIn("video", transforms)
        self.assertIn("audio", transforms)

    def test_cli_default_final_root_mines_final_artifacts_without_eval_arg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            final_root = root / "final"
            final_root.mkdir()
            out_path = root / "hard-regression.json"
            (final_root / "image-benchmark.json").write_text(
                json.dumps(
                    {
                        "dataset_citations": ["https://example.test/image-benchmark"],
                        "hard_misses": {
                            "false_negative": [
                                {
                                    "path": "image/test/jpeg_q75/ai/sample.png",
                                    "label": "ai",
                                    "predicted": "real",
                                    "score": 24,
                                    "sha256": "abc123",
                                    "generator": "midjourney",
                                }
                            ]
                        },
                    }
                ),
                encoding="utf-8",
            )
            (final_root / "source-eval.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "source/open-set.png",
                                "expected": "unknown_open_set",
                                "predicted": "stable-diffusion",
                                "correct": False,
                                "confidence": 0.74,
                                "sha256": "def456",
                                "failure_class": "ood_abstention_miss",
                                "source_citation": "https://example.test/source-open-set",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "hard-regression",
                    "--final-root",
                    str(final_root),
                    "--out",
                    str(out_path),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=False,
            )
            payload = _mapping(json.loads(out_path.read_text(encoding="utf-8")))

        self.assertEqual(completed.returncode, 0, completed.stderr)
        summary = _mapping(payload["summary"])
        release_gate = _mapping(payload["release_gate"])
        blockers = _strings(release_gate["blockers"])
        self.assertGreaterEqual(_int_value(summary["managed_hard_examples"]), 2)
        self.assertIn("hard_regression_open:image_false_negative", blockers)
        self.assertIn("hard_regression_open:ood_abstention_miss", blockers)

    def test_cli_explicit_eval_does_not_mix_default_final_source_eval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            final_root = root / "final"
            final_root.mkdir()
            eval_path = root / "only-eval.json"
            out_path = root / "hard-regression.json"
            eval_path.write_text(
                json.dumps({"items": [{"path": "image/only.png", "label": "ai", "predicted": "real", "sha256": "only001"}]}),
                encoding="utf-8",
            )
            (final_root / "source-eval.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "source/should-not-merge.png",
                                "expected": "unknown_open_set",
                                "predicted": "midjourney",
                                "correct": False,
                                "confidence": 0.8,
                                "sha256": "source001",
                                "failure_class": "ood_abstention_miss",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "hard-regression",
                    "--eval",
                    str(eval_path),
                    "--final-root",
                    str(final_root),
                    "--out",
                    str(out_path),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=False,
            )
            payload = _mapping(json.loads(out_path.read_text(encoding="utf-8")))

        self.assertEqual(completed.returncode, 0, completed.stderr)
        summary = _mapping(payload["summary"])
        release_gate = _mapping(payload["release_gate"])
        blockers = _strings(release_gate["blockers"])
        self.assertEqual(_int_value(summary["managed_hard_examples"]), 1)
        self.assertIn("hard_regression_open:image_false_negative", blockers)
        self.assertNotIn("hard_regression_open:ood_abstention_miss", blockers)


if __name__ == "__main__":
    unittest.main()
