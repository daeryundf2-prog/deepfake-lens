from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.mining import build_hard_example_report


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


class HardExamplesWave10Test(unittest.TestCase):
    def test_release_gate_clears_when_all_hard_regressions_are_fixed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_path = root / "fixed-image.png"
            image_path.write_bytes(b"synthetic image")
            eval_path = root / "previous-eval.json"
            current_eval = root / "current-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(image_path),
                                "label": "ai",
                                "predicted": "real",
                                "score": 10,
                                "generator": "sdxl",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            current_eval.write_text(
                json.dumps({"items": [{"path": str(image_path), "label": "ai", "predicted": "ai", "score": 93}]}),
                encoding="utf-8",
            )

            report = build_hard_example_report(eval_path=eval_path, current_eval_path=current_eval, label_source="public-review")

        release_gate = _mapping(report["release_gate"])
        summary = _mapping(report["summary"])
        self.assertEqual(summary["hard_regression_open_failures"], 0)
        self.assertEqual(release_gate["status"], "clear")
        self.assertNotIn("hard_regression_not_improved", _strings(release_gate["blockers"]))

    def test_reason_modality_manifests_are_metadata_only_and_block_unfixed_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_path = root / "image-fn.png"
            audio_path = root / "audio-miss.wav"
            video_path = root / "clip-miss.mp4"
            camera_path = root / "camera-fp.png"
            image_path.write_bytes(b"synthetic image")
            audio_path.write_bytes(b"synthetic audio")
            video_path.write_bytes(b"synthetic video")
            camera_path.write_bytes(b"camera image")
            eval_path = root / "previous-eval.json"
            current_eval = root / "current-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "case_summary": {
                            "false_negatives": [
                                {"path": str(image_path), "label": "ai", "predicted": "real", "score": 12, "generator": "sdxl"},
                                {"path": str(video_path), "label": "ai", "predicted": "real", "score": 14, "source": "video"},
                                {"path": str(audio_path), "label": "spoof", "predicted": "bonafide", "score": 18, "source": "audio"},
                            ],
                            "false_positives": [
                                {"path": str(camera_path), "label": "real", "predicted": "ai", "score": 91, "source": "camera"}
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )
            current_eval.write_text(
                json.dumps(
                    {
                        "items": [
                            {"path": str(image_path), "label": "ai", "predicted": "real", "score": 22},
                            {"path": str(audio_path), "label": "spoof", "predicted": "bonafide", "score": 24},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = build_hard_example_report(eval_path=eval_path, current_eval_path=current_eval, label_source="restricted-public-review")

        grouped = _rows(report["hard_regression_manifests"])
        release_gate = _mapping(report["release_gate"])
        summary = _mapping(report["summary"])
        buckets = {(row["modality"], row["reason"]) for row in grouped}
        self.assertIn(("image", "image_false_negative"), buckets)
        self.assertIn(("image", "image_false_positive"), buckets)
        self.assertIn(("video", "video_clip_miss"), buckets)
        self.assertIn(("audio", "audio_spoof_miss"), buckets)
        self.assertEqual(summary["hard_regression_open_failures"], 4)
        self.assertEqual(release_gate["status"], "blocked")
        self.assertIn("hard_regression_not_improved", _strings(release_gate["blockers"]))
        for manifest in grouped:
            for item in _rows(manifest["items"]):
                self.assertIn("path", item)
                self.assertIn("file_sha256", item)
                self.assertNotIn("bytes", item)
                self.assertNotIn("content", item)
                self.assertIn("--split hard-regression", str(item["retest_command"]))

    def test_missing_current_eval_rows_block_hard_regression_readiness_when_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stale_path = root / "stale-video.mp4"
            stale_path.write_bytes(b"synthetic video")
            eval_path = root / "previous-eval.json"
            current_eval = root / "current-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(stale_path),
                                "label": "ai",
                                "predicted": "real",
                                "score": 14,
                                "source": "video",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            current_eval.write_text(json.dumps({"items": []}), encoding="utf-8")

            report = build_hard_example_report(eval_path=eval_path, current_eval_path=current_eval, label_source="public-review")

        regression = _mapping(report["regression"])
        release_gate = _mapping(report["release_gate"])
        summary = _mapping(report["summary"])
        regression_items = _rows(regression["items"])
        self.assertEqual(regression_items[0]["current_status"], "missing_current")
        self.assertEqual(summary["hard_regression_open_failures"], 1)
        self.assertEqual(release_gate["status"], "blocked")
        self.assertIn("hard_regression_not_improved", _strings(release_gate["blockers"]))

    def test_source_attribution_and_provenance_conflicts_get_reason_specific_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_eval = root / "source-eval.json"
            source_path = root / "source.png"
            source_path.write_bytes(b"source attribution")
            provenance_path = root / "provenance"
            provenance_path.write_bytes(b"provenance conflict")
            source_eval.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(source_path),
                                "expected": "flux",
                                "predicted": "ideogram",
                                "correct": False,
                                "confidence": 0.88,
                            },
                            {
                                "path": str(provenance_path),
                                "expected": "provenance_verified",
                                "predicted": "detector_ai",
                                "unknown": True,
                                "confidence": 0.0,
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = build_hard_example_report(source_eval_path=source_eval, label_source="public-review")

        grouped = _rows(report["hard_regression_manifests"])
        buckets = {(row["modality"], row["reason"]) for row in grouped}
        self.assertIn(("image", "source_false_attribution"), buckets)
        self.assertIn(("unknown", "provenance_conflict"), buckets)

    def test_unretestable_failures_are_documented_exclusions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eval_path = root / "previous-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "case_summary": {
                            "false_negatives": [
                                {"label": "ai", "predicted": "real", "score": 17, "generator": "unattributed-public-sample"}
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )

            report = build_hard_example_report(eval_path=eval_path, label_source="public-review")

        manifests = _rows(report["hard_regression_manifests"])
        exclusions = _rows(report["hard_regression_exclusions"])
        summary = _mapping(report["summary"])
        self.assertEqual(manifests, [])
        self.assertEqual(summary["hard_regression_exclusions"], 1)
        self.assertEqual(exclusions[0]["reason"], "missing_path_or_fingerprint")
        self.assertEqual(exclusions[0]["failure_mode"], "false_negative")


if __name__ == "__main__":
    unittest.main()
