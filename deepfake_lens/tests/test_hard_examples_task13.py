from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import deepfake_lens.failure_loop as failure_loop
from deepfake_lens.datasets import file_fingerprint
from deepfake_lens.mining import build_hard_example_report


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected row list, got {type(value).__name__}")
    rows: list[dict[str, object]] = []
    for item in value:
        rows.append(_mapping(item))
    return rows


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"expected string list, got {type(value).__name__}")
    return [item for item in value if isinstance(item, str)]


class HardExamplesTask13Test(unittest.TestCase):
    def test_failure_loop_exports_hash_backed_hard_example_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eval_path = root / "public-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "dataset": {"root": str(root), "total": 3, "positive": 2, "negative": 1},
                        "manifest_path": str(root / "manifest.json"),
                        "threshold": 50,
                        "threshold_source": "fixture",
                        "items": [
                            {
                                "path": "ai/sdxl-jpeg.png",
                                "label": "ai",
                                "predicted": "real",
                                "score": 18,
                                "sha256": "a" * 64,
                                "source_dataset": "aigc-detection-benchmark",
                                "source": "aigc-detection-benchmark",
                                "split": "heldout",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/aigc",
                                "generator": "sdxl",
                                "source_family": "diffusion",
                                "transform": "jpeg-q75",
                            },
                            {
                                "path": "real/camera.png",
                                "label": "real",
                                "predicted": "ai",
                                "score": 91,
                                "sha256": "b" * 64,
                                "source_dataset": "defactify-ms-cocoai",
                                "source": "defactify-ms-cocoai",
                                "split": "heldout",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/defactify",
                                "source_family": "camera",
                                "transform": "clean",
                            },
                            {
                                "path": "ai/missing-hash.png",
                                "label": "ai",
                                "predicted": "real",
                                "score": 20,
                                "source_dataset": "x-aigd",
                                "source": "x-aigd",
                                "split": "heldout",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/x-aigd",
                                "generator": "ideogram",
                                "source_family": "diffusion",
                                "transform": "resize",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            report = failure_loop.build_failure_retest_report([eval_path], artifact_root=root / "failure-loop")
            manifest = _mapping(failure_loop.build_failure_hard_example_manifest(report))

        items = _rows(manifest["items"])
        blockers = _rows(manifest["blockers"])
        grouped = _mapping(manifest["grouped_failures"])
        generator_groups = _rows(grouped["by_generator"])
        transform_groups = _rows(grouped["by_transform"])
        actions = _rows(report["recommended_actions"])

        self.assertEqual(manifest["status"], "blocked")
        self.assertEqual(items[0]["file_sha256"], "a" * 64)
        self.assertEqual(items[0]["failure_mode"], "false_negative")
        self.assertEqual(items[0]["source_dataset"], "aigc-detection-benchmark")
        self.assertEqual(items[0]["split"], "heldout")
        self.assertEqual(items[0]["license"], "CC-BY-4.0")
        self.assertEqual(items[0]["citation_url"], "https://example.test/aigc")
        self.assertEqual(items[0]["generator"], "sdxl")
        self.assertEqual(items[0]["transform"], "jpeg-q75")
        self.assertTrue(any(row["code"] == "missing_hash" for row in blockers))
        self.assertTrue(any(row["generator"] == "sdxl" for row in generator_groups))
        self.assertTrue(any(row["transform"] == "jpeg-q75" for row in transform_groups))
        self.assertTrue(any(" eval " in str(row["command"]) or " benchmark " in str(row["command"]) for row in actions))

    def test_managed_manifest_regression_and_hash_leakage_when_current_eval_fixes_previous_miss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_path = root / "ai-fixed.png"
            real_path = root / "real-fixed.png"
            ai_path.write_bytes(b"synthetic fixture")
            real_path.write_bytes(b"camera fixture")
            previous_eval = root / "previous-eval.json"
            current_eval = root / "current-eval.json"
            train_manifest = root / "train-manifest.json"
            previous_eval.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(ai_path),
                                "label": "ai",
                                "expected": "ai",
                                "predicted_label": "real",
                                "score": 0.12,
                                "source": "aigc-fixture",
                                "generator": "diffusion-v1",
                            },
                            {
                                "path": str(real_path),
                                "label": "real",
                                "expected": "real",
                                "predicted_label": "ai",
                                "score": 0.91,
                                "source": "camera-fixture",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            current_eval.write_text(
                json.dumps(
                    {
                        "items": [
                            {"path": str(ai_path), "label": "ai", "expected": "ai", "predicted_label": "ai", "score": 0.87},
                            {"path": str(real_path), "label": "real", "expected": "real", "predicted_label": "real", "score": 0.18},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            train_manifest.write_text(
                json.dumps({"records": [{"path": str(ai_path), "fingerprint": file_fingerprint(ai_path), "split": "train"}]}),
                encoding="utf-8",
            )

            report = build_hard_example_report(
                eval_path=previous_eval,
                current_eval_path=current_eval,
                train_manifest_path=train_manifest,
                label_source="public-benchmark-fixture",
                license_name="CC-BY-4.0",
                source_permission="redistribution_allowed",
                media_type="image",
                detector_profile="task13-detector",
            )

            manifest = _mapping(report["hard_example_manifest"])
            manifest_items = _rows(manifest["items"])
            regression = _mapping(report["regression"])
            regression_items = _rows(regression["items"])
            split_leakage = _mapping(report["split_leakage"])
            release_notes = _mapping(report["release_notes"])
            self.assertEqual(manifest["manifest_type"], "hard-examples-regression-only")
            self.assertTrue(all(item["split_assignment"] == "hard-regression" for item in manifest_items))
            self.assertTrue(all(item["file_sha256"] for item in manifest_items))
            self.assertEqual(manifest_items[0]["label_source"], "public-benchmark-fixture")
            self.assertEqual(manifest_items[0]["license"], "CC-BY-4.0")
            self.assertEqual(regression_items[0]["current_status"], "fixed")
            self.assertEqual(split_leakage["status"], "blocked")
            self.assertIn("hard_example_hash_in_train_manifest", _strings(split_leakage["blockers"]))
            self.assertIn("diffusion-v1", _strings(release_notes["known_weak_families"]))
            self.assertTrue(_rows(release_notes["fixed_failures"]))

    def test_public_pack_rejects_private_or_unlicensed_hard_examples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_path = root / "private.png"
            sample_path.write_bytes(b"private fixture")
            eval_path = root / "eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(sample_path),
                                "label": "ai",
                                "expected": "ai",
                                "predicted_label": "real",
                                "score": 0.21,
                                "source": "private-review",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = build_hard_example_report(eval_path=eval_path, public_pack=True, label_source="private-review")

            public_pack = _mapping(report["public_pack"])
            self.assertEqual(public_pack["status"], "rejected")
            self.assertIn("missing_license_or_permission", _strings(public_pack["blockers"]))

    def test_cli_writes_rejection_artifact_when_public_pack_is_missing_permission(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_path = root / "private.png"
            sample_path.write_bytes(b"private fixture")
            eval_path = root / "eval.json"
            out_path = root / "private-reject.json"
            eval_path.write_text(
                json.dumps({"items": [{"path": str(sample_path), "label": "ai", "expected": "ai", "predicted_label": "real"}]}),
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "hard-examples",
                    "--eval",
                    str(eval_path),
                    "--out",
                    str(out_path),
                    "--public-pack",
                    "--label-source",
                    "private-review",
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(completed.returncode, 2)
            payload = _mapping(json.loads(out_path.read_text(encoding="utf-8")))
            public_pack = _mapping(payload["public_pack"])
            self.assertEqual(public_pack["status"], "rejected")
            self.assertIn("missing_license_or_permission", _strings(public_pack["blockers"]))

    def test_cli_blocks_heldout_leakage_and_writes_retest_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_path = root / "missed-ai.png"
            sample_path.write_bytes(b"missed ai fixture")
            fingerprint = file_fingerprint(sample_path)
            eval_path = root / "eval.json"
            heldout_manifest = root / "heldout.json"
            out_path = root / "hard-examples.json"
            manifest_out = root / "hard-manifest.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": str(sample_path),
                                "label": "ai",
                                "expected": "ai",
                                "predicted_label": "real",
                                "score": 0.11,
                                "source": "public-fixture",
                                "generator": "generator-x",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            heldout_manifest.write_text(json.dumps({"records": [{"path": str(sample_path), "fingerprint": fingerprint, "split": "heldout"}]}), encoding="utf-8")

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "hard-examples",
                    "--eval",
                    str(eval_path),
                    "--heldout-manifest",
                    str(heldout_manifest),
                    "--out",
                    str(out_path),
                    "--manifest-out",
                    str(manifest_out),
                    "--label-source",
                    "public-fixture",
                    "--license",
                    "CC-BY-4.0",
                    "--source-permission",
                    "redistribution_allowed",
                    "--detector-profile",
                    "heldout-v1",
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(completed.returncode, 2)
            payload = _mapping(json.loads(out_path.read_text(encoding="utf-8")))
            release_gate = _mapping(payload["release_gate"])
            manifest = _mapping(json.loads(manifest_out.read_text(encoding="utf-8")))
            manifest_item = _rows(manifest["items"])[0]

            self.assertEqual(release_gate["status"], "blocked")
            self.assertIn("hard_example_hash_in_heldout_manifest", _strings(release_gate["blockers"]))
            self.assertIn("hard-regression", str(manifest_item["retest_command"]))
            self.assertEqual(manifest_item["claim_downgrade"], "review_only_not_claim_basis")


if __name__ == "__main__":
    unittest.main()
