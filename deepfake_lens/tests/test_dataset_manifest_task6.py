from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.cli import main as cli_main
from deepfake_lens.datasets import plan_dataset_splits, validate_split_manifest, write_imported_manifest, write_split_manifest_validation
from deepfake_lens.json_types import int_value, object_rows, object_value, string_list


class DatasetManifestTask6Tests(unittest.TestCase):
    def test_public_import_preserves_claim_validation_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_path = root / "test" / "1_fake" / "SDXL" / "sample.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(b"public sample bytes")
            csv_path = root / "public_rows.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "path,label,split,source,generator,source_label,license",
                        "test/1_fake/SDXL/sample.png,ai,test,AIGC-Detection-Benchmark,SDXL,sdxl,https://example.test/aigc",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            imported = root / "imported.json"

            write_imported_manifest(csv_path, imported, root=root, preset="generic")
            validation = validate_split_manifest(imported, root=root)
            imported_payload = object_value(json.loads(imported.read_text(encoding="utf-8")))
            record = object_rows(imported_payload["records"])[0]

        self.assertEqual(record["media_type"], "image")
        self.assertEqual(record["citation_url"], "https://example.test/aigc")
        self.assertTrue(validation["valid"], validation["blocker_codes"])
        self.assertNotIn("missing_media_type", string_list(validation["blocker_codes"]))
        self.assertNotIn("missing_citation_url", string_list(validation["blocker_codes"]))

    def test_public_import_maps_labeled_test_split_to_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_path = root / "labeled_test" / "1_fake" / "flux" / "sample.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(b"public sample bytes")
            csv_path = root / "public_rows.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "path,label,split,source,generator,source_label,license",
                        "labeled_test/1_fake/flux/sample.png,ai,labeled_test,X-AIGD,flux.1_dev,flux.1_dev,https://example.test/x-aigd",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            imported = root / "imported.json"

            write_imported_manifest(csv_path, imported, root=root, preset="generic")
            imported_payload = object_value(json.loads(imported.read_text(encoding="utf-8")))
            record = object_rows(imported_payload["records"])[0]

        self.assertEqual(record["split"], "test")

    def test_missing_license_citation_and_split_leakage_fail_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            duplicate_sha = "a" * 64
            manifest = root / "leaky-manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "records": [
                            {
                                "path": "train/ai/sample.png",
                                "media_type": "image",
                                "label": "ai",
                                "split": "train",
                                "sha256": duplicate_sha,
                                "source_label": "stable-diffusion",
                                "source_dataset": "fixture",
                                "citation_url": "https://example.test/dataset",
                                "label_source": "official_manifest",
                            },
                            {
                                "path": "heldout/ai/sample-copy.png",
                                "media_type": "image",
                                "label": "ai",
                                "split": "held-out",
                                "sha256": duplicate_sha,
                                "source_label": "stable-diffusion",
                                "source_dataset": "fixture",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/dataset",
                                "label_source": "official_manifest",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            validation = validate_split_manifest(manifest, root=root)

        self.assertFalse(validation["valid"])
        self.assertEqual(validation["status"], "fail")
        self.assertEqual(validation["claim_ceiling"], "not-claimable")
        self.assertIn("split_leakage", string_list(validation["blocker_codes"]))
        self.assertIn("missing_license", string_list(validation["blocker_codes"]))
        self.assertEqual(object_value(validation["license_status"])["with_license"], 1)
        self.assertEqual(validation["split_leakage_status"], "fail")

    def test_valid_multimodal_manifest_passes_but_stays_sample_only_when_small(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "valid-manifest.json"
            manifest.write_text(json.dumps({"records": _valid_rows()}) + "\n", encoding="utf-8")
            out = root / "validation.json"

            validation = write_split_manifest_validation(manifest, out, root=root)
            cli_out = root / "cli-validation.json"
            exit_code = cli_main(["dataset-validate", str(manifest), "--root", str(root), "--out", str(cli_out)])
            out_text = out.read_text(encoding="utf-8")
            cli_out_text = cli_out.read_text(encoding="utf-8")

        self.assertEqual(exit_code, 0)
        self.assertTrue(validation["valid"])
        self.assertEqual(validation["status"], "pass")
        self.assertEqual(validation["claim_ceiling"], "sample-only")
        self.assertEqual(object_value(validation["license_status"])["status"], "pass")
        self.assertEqual(validation["split_leakage_status"], "pass")
        sample_counts = object_value(validation["sample_counts"])
        by_media_type = object_value(sample_counts["by_media_type"])
        image_counts = object_value(by_media_type["image"])
        video_counts = object_value(by_media_type["video"])
        self.assertEqual(object_value(image_counts["held-out"])["positive"], 1)
        self.assertEqual(object_value(video_counts["held-out"])["negative"], 1)
        self.assertIn("https://example.test/image", string_list(validation["citation_urls"]))
        self.assertIn("L3", object_value(validation["claim_thresholds"]))
        self.assertIn("deepfake-lens-split-manifest-validation-v1", out_text)
        self.assertIn("sample-only", cli_out_text)

    def test_balanced_split_builder_assigns_commercial_roles_by_label_bucket(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(12):
                label_dir = "ai" if index % 2 == 0 else "real"
                family_dir = "flux" if index % 4 < 2 else "sdxl"
                path = root / "pool" / label_dir / family_dir / f"sample-{index}.txt"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"{label_dir} sample {index}\n", encoding="utf-8")

            plan = plan_dataset_splits(root, train_ratio=0.25, val_ratio=0.25, test_ratio=0.25, hidden_final_ratio=0.25)

        self.assertEqual(plan["version"], "deepfake-lens-balanced-split-plan-v1")
        self.assertEqual(plan["roles"], ["train", "calibration", "test", "hidden-final"])
        counts = object_value(plan["counts"])
        self.assertEqual(counts["train"], 3)
        self.assertEqual(counts["calibration"], 3)
        self.assertEqual(counts["test"], 3)
        self.assertEqual(counts["hidden-final"], 3)
        balance = object_value(plan["balance"])
        by_role = object_value(balance["by_role"])
        for role in ("train", "calibration", "test", "hidden-final"):
            role_counts = object_value(by_role[role])
            self.assertGreaterEqual(int_value(role_counts["positive"]), 1)
            self.assertGreaterEqual(int_value(role_counts["negative"]), 1)
        records = object_rows(plan["records"])
        hidden_records = [record for record in records if record["planned_split"] == "hidden-final"]
        self.assertTrue(hidden_records)
        for record in hidden_records:
            self.assertFalse(record["may_feed_training"])
            self.assertFalse(record["may_feed_threshold_tuning"])
            self.assertFalse(record["may_feed_model_selection"])
            self.assertFalse(record["may_feed_hard_example_mining"])

    def test_balanced_sampler_rejects_positive_only_threshold_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "positive-only.json"
            rows = [
                _row(30, media_type="image", label="ai", source_label="flux") | {"split": "train"},
                _row(31, media_type="image", label="ai", source_label="sdxl") | {"split": "calibration"},
                _row(32, media_type="image", label="ai", source_label="midjourney") | {"split": "held-out"},
            ]
            manifest.write_text(json.dumps({"records": rows}) + "\n", encoding="utf-8")

            validation = validate_split_manifest(manifest, root=root)

        self.assertTrue(validation["valid"], validation["blocker_codes"])
        self.assertEqual(validation["claim_ceiling"], "sample-only")
        calibration = object_value(validation["calibration_readiness"])
        self.assertFalse(calibration["binary_threshold_calibration_allowed"])
        self.assertIn("negative", " ".join(string_list(calibration["blockers"])))
        balance = object_value(validation["balance_summary"])
        by_split = object_value(balance["by_split"])
        calibration_split = object_value(by_split["calibration"])
        heldout_split = object_value(by_split["held-out"])
        self.assertEqual(calibration_split["positive"], 1)
        self.assertEqual(calibration_split["negative"], 0)
        self.assertEqual(heldout_split["positive"], 1)
        source_labels = object_value(balance["source_labels"])
        self.assertEqual(source_labels["flux"], 1)
        self.assertEqual(source_labels["midjourney"], 1)

    def test_hidden_final_and_hard_regression_splits_are_explicit_and_disjoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            duplicate_sha = "b" * 64
            manifest = root / "hidden-final-leak.json"
            records = [
                _row(20, media_type="image", label="ai", source_label="sdxl"),
                _row(21, media_type="image", label="real", source_label="real-camera"),
                _row(22, media_type="image", label="ai", source_label="sdxl") | {"split": "hard-regression"},
                _row(23, media_type="image", label="real", source_label="real-camera") | {"split": "hidden-final"},
                _row(24, media_type="image", label="ai", source_label="sdxl") | {"split": "train", "sha256": duplicate_sha},
                _row(25, media_type="image", label="ai", source_label="sdxl") | {"split": "hidden-final", "sha256": duplicate_sha},
            ]
            manifest.write_text(json.dumps({"records": records}) + "\n", encoding="utf-8")

            validation = validate_split_manifest(manifest, root=root)

        split_policy = object_value(validation["split_policy"])
        self.assertIn("hard-regression", string_list(split_policy["required_disjoint_splits"]))
        self.assertIn("hidden-final", string_list(split_policy["required_disjoint_splits"]))
        self.assertIn("hidden_final_leakage", string_list(validation["blocker_codes"]))
        self.assertIn("split_leakage", string_list(validation["blocker_codes"]))
        self.assertEqual(validation["split_leakage_status"], "fail")

    def test_validation_blocks_illegal_role_use_and_caps_missing_balance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "illegal-role-use.json"
            rows = [
                _row(40, media_type="image", label="ai", source_label="flux") | {"split": "train"},
                _row(41, media_type="image", label="real", source_label="real-camera") | {"split": "train"},
                _row(42, media_type="image", label="ai", source_label="sdxl") | {"split": "hidden-final", "allowed_use": "training"},
                _row(43, media_type="image", label="real", source_label="real-camera") | {
                    "split": "test",
                    "evaluation_only": True,
                    "allowed_use": "hard-example-mining",
                },
            ]
            manifest.write_text(json.dumps({"records": rows}) + "\n", encoding="utf-8")

            validation = validate_split_manifest(manifest, root=root)

        self.assertFalse(validation["valid"])
        self.assertEqual(validation["claim_ceiling"], "not-claimable")
        self.assertIn("illegal_split_role_use", string_list(validation["blocker_codes"]))
        split_policy = object_value(validation["split_policy"])
        blocked_roles = object_value(split_policy["blocked_training_roles"])
        self.assertIn("hidden-final", string_list(blocked_roles["training"]))
        self.assertIn("evaluation-only", string_list(blocked_roles["threshold_tuning"]))
        balance = object_value(validation["balance_summary"])
        self.assertEqual(balance["status"], "fail")
        self.assertIn("missing_calibration_split", string_list(balance["blocker_codes"]))


def _valid_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index, media_type in enumerate(("image", "video", "audio"), start=1):
        rows.append(_row(index * 2, media_type=media_type, label="ai", source_label=f"{media_type}-generator"))
        rows.append(_row(index * 2 + 1, media_type=media_type, label="real", source_label="real-reference"))
    return rows


def _row(index: int, *, media_type: str, label: str, source_label: str) -> dict[str, object]:
    return {
        "path": f"heldout/{media_type}/{label}-{index}.dat",
        "media_type": media_type,
        "label": label,
        "split": "held-out",
        "sha256": f"{index:064x}",
        "source_label": source_label,
        "source_dataset": f"fixture-{media_type}",
        "license": "CC-BY-4.0",
        "citation_url": f"https://example.test/{media_type}",
        "label_source": "official_manifest",
    }


if __name__ == "__main__":
    unittest.main()
