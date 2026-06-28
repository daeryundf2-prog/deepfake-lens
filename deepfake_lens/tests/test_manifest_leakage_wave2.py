from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.benchmark import attach_manifest_validation
from deepfake_lens.datasets import validate_split_manifest
from deepfake_lens.json_types import object_value, string_list


class ManifestLeakageWave2Tests(unittest.TestCase):
    def test_duplicate_calibration_train_test_leakage_still_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="train", sha256="a" * 64),
                    _row(2, split="calibration", sha256="a" * 64),
                    _row(3, split="test", sha256="a" * 64),
                ],
            )

            validation = validate_split_manifest(manifest)

        self.assertFalse(validation["valid"])
        self.assertEqual(validation["split_leakage_status"], "fail")
        self.assertIn("split_leakage", string_list(validation["blocker_codes"]))
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["exact"])["status"], "fail")

    def test_video_frame_source_video_leakage_fails_with_specific_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="train") | {"source_video_id": "clip-1", "frame_cluster_id": "clip-1-scene-a"},
                    _row(2, split="test") | {"source_video_id": "clip-1", "frame_cluster_id": "clip-1-scene-a"},
                ],
            )

            validation = validate_split_manifest(manifest)

        self.assertFalse(validation["valid"])
        self.assertIn("video_frame_split_leakage", string_list(validation["blocker_codes"]))
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["video_frame"])["status"], "fail")

    def test_prompt_and_export_batch_leakage_fails_with_specific_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="train") | {"prompt_id": "prompt-1", "export_batch_id": "batch-7"},
                    _row(2, split="test") | {"prompt_id": "prompt-1", "export_batch_id": "batch-7"},
                ],
            )

            validation = validate_split_manifest(manifest)

        self.assertIn("prompt_batch_split_leakage", string_list(validation["blocker_codes"]))
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["prompt_batch"])["status"], "fail")

    def test_speaker_and_voice_leakage_fails_with_specific_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="train", media_type="audio") | {"speaker_id": "speaker-1", "voice_id": "voice-1"},
                    _row(2, split="test", media_type="audio") | {"speaker_id": "speaker-1", "voice_id": "voice-1"},
                ],
            )

            validation = validate_split_manifest(manifest)

        self.assertIn("speaker_split_leakage", string_list(validation["blocker_codes"]))
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["speaker"])["status"], "fail")

    def test_source_family_generator_leakage_fails_for_attribution_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="train") | {"task": "source_attribution", "source_family": "image-generator", "generator": "sora"},
                    _row(2, split="test") | {"task": "source_attribution", "source_family": "image-generator", "generator": "sora"},
                ],
            )

            validation = validate_split_manifest(manifest)
            benchmark = attach_manifest_validation({"rows": [{"samples": 2}]}, validation)

        self.assertIn("source_family_split_leakage", string_list(validation["blocker_codes"]))
        self.assertEqual(validation["split_leakage_status"], "fail")
        self.assertEqual(benchmark["split_leakage_status"], "fail")
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["source_family"])["status"], "fail")

    def test_evaluation_only_source_video_does_not_block_video_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_manifest(
                Path(tmp),
                [
                    _row(1, split="test") | {"source_video_id": "clip-eval", "evaluation_only": True},
                    _row(2, split="held-out") | {"source_video_id": "clip-eval", "evaluation_only": True},
                ],
            )

            validation = validate_split_manifest(manifest)

        self.assertNotIn("video_frame_split_leakage", string_list(validation["blocker_codes"]))
        report = object_value(validation["leakage_report"])
        self.assertEqual(object_value(report["video_frame"])["status"], "pass")

    def test_manifest_absolute_and_parent_paths_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = _write_manifest(
                root,
                [
                    _row(1, split="train") | {"path": "/tmp/deepfake-lens-outside.png"},
                    _row(2, split="test") | {"path": "../outside.png"},
                ],
            )

            validation = validate_split_manifest(manifest, root=root / "dataset")

        self.assertFalse(validation["valid"])
        self.assertIn("path_traversal", string_list(validation["blocker_codes"]))


def _write_manifest(root: Path, rows: list[dict[str, object]]) -> Path:
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps({"records": rows}) + "\n", encoding="utf-8")
    return manifest


def _row(index: int, *, split: str, media_type: str = "image", sha256: str | None = None) -> dict[str, object]:
    return {
        "path": f"{split}/sample-{index}.dat",
        "media_type": media_type,
        "label": "ai",
        "split": split,
        "sha256": sha256 or f"{index:064x}",
        "source_label": f"source-{index}",
        "source_dataset": "fixture",
        "license": "CC-BY-4.0",
        "citation_url": "https://example.test/dataset",
        "label_source": "official_manifest",
    }
