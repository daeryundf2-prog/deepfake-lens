from __future__ import annotations

import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from deepfake_lens.cli import main as cli_main
from deepfake_lens.fusion_types import FusionProfile
from deepfake_lens.json_types import object_list, object_value, string_list
from deepfake_lens.model_registry import build_runtime_profile


class ImageBenchmarkTask7Tests(unittest.TestCase):
    def test_benchmark_matrix_separates_model_coverage_and_claim_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "image-heldout.json"
            _write_image_fixture(root, manifest)
            records = object_list(json.loads(manifest.read_text(encoding="utf-8"))["records"])
            score_profile = root / "score-profile.json"
            missing_profile = root / "missing-ai-source-profile.json"
            fusion_profile_path = root / "fusion-profile.json"
            out = root / "benchmark-matrix.json"

            score_map = {}
            for record in records:
                row = object_value(record)
                path = root / str(row["path"])
                score_map[str(path)] = 0.93 if row["label"] == "ai" else 0.07
            score_profile.write_text(
                json.dumps(
                    {
                        "type": "score-sidecar-v1",
                        "name": "fixture score map detector",
                        "profile_id": "fixture-score-map",
                        "claim_ceiling": "L2 model-score-only",
                        "score_map": score_map,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            missing_profile.write_text(
                json.dumps(build_runtime_profile("ai-source-detector-onnx", root / "missing.onnx"), ensure_ascii=False, indent=2)
                + "\n",
                encoding="utf-8",
            )
            fusion_profile_path.write_text(
                json.dumps(
                    FusionProfile(
                        version="fusion-profile-v1",
                        weights={"metadata": 0.2, "pixel": 0.2, "external_model": 0.5, "source": 0.1},
                        threshold=55,
                    ).to_json(),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

            exit_code = cli_main(
                [
                    "benchmark",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--validate-manifest",
                    "--split",
                    "heldout",
                    "--pixel-modes",
                    "off,fast",
                    "--model-path",
                    str(score_profile),
                    "--model-path",
                    str(missing_profile),
                    "--fusion-profile",
                    str(fusion_profile_path),
                    "--json-out",
                    str(out),
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        self.assertEqual(exit_code, 0)
        rows = [object_value(row) for row in object_list(payload["rows"])]
        matrix = [object_value(row) for row in object_list(payload["benchmark_matrix"])]
        self.assertEqual(len(matrix), len(rows))
        self.assertTrue(matrix)
        for row in rows:
            self.assertIn("model_coverage", row)
            self.assertIn("threshold_source", row)
            self.assertEqual(row["split_filter"], "heldout")
            self.assertIn("claim_ceiling", row)
            self.assertIn("lane_claim_ceiling", row)
        lanes = {str(row["matrix_lane"]) for row in rows}
        self.assertGreaterEqual(lanes, {"pixel-only", "model-profile", "fusion-profile"})
        available_model = next(row for row in rows if row["profile_id"] == "fixture-score-map")
        unavailable_model = next(row for row in rows if row["profile_id"] == "ai-source-detector-onnx")
        fusion_row = next(row for row in rows if row["matrix_lane"] == "fusion-profile" and row["profile_id"] == "fixture-score-map")
        best = object_value(payload["best"])
        self.assertEqual(object_value(available_model["model_coverage"])["status"], "available")
        self.assertEqual(unavailable_model["lane_claim_ceiling"], "unsupported")
        self.assertEqual(object_value(unavailable_model["model_coverage"])["status"], "unsupported")
        self.assertFalse(unavailable_model["rank_eligible"])
        self.assertNotEqual(best["profile_id"], "ai-source-detector-onnx")
        contributions = object_value(fusion_row["signal_contributions"])
        self.assertGreater(float(str(object_value(contributions["external_model"])["weight"])), 0.0)
        self.assertTrue(object_list(fusion_row["limitations"]))
        self.assertIn("fusion_weight", object_value(contributions["external_model"]))

    def test_validated_heldout_manifest_keeps_small_image_benchmark_sample_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "image-heldout.json"
            _write_image_fixture(root, manifest)
            out = root / "benchmark.json"
            md_out = root / "benchmark.md"

            exit_code = cli_main(
                [
                    "benchmark",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--validate-manifest",
                    "--split",
                    "heldout",
                    "--json-out",
                    str(out),
                    "--md-out",
                    str(md_out),
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        rows = [object_value(row) for row in object_list(payload["rows"])]
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["claim_ceiling"], "sample-only")
        self.assertEqual(payload["split_leakage_status"], "pass")
        self.assertIn("https://example.test/task7-image", string_list(payload["dataset_citations"]))
        self.assertIn("stable-diffusion-fixture", string_list(payload["supported_generator_families"]))
        boundaries = object_value(payload["claim_evidence_boundaries"])
        l3_counts = object_value(object_value(boundaries["l3"])["sample_count_eligibility"])
        l4_counts = object_value(object_value(boundaries["l4"])["sample_count_eligibility"])
        self.assertFalse(bool(l3_counts["eligible"]))
        self.assertFalse(bool(l4_counts["eligible"]))
        self.assertIn("heldout_positive_count_below_500", string_list(object_value(boundaries["l4"])["blockers"]))
        self.assertEqual({4}, {row.get("samples") for row in rows})
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["claim_ceiling"], "sample-only")
            self.assertEqual(object_value(row["quality_gate"])["status"], "smoke_only")
            self.assertTrue(row["threshold"] is not None)
            self.assertIn("false_positive_rate", row)
            self.assertIn("false_negative_rate", row)
            self.assertIn("average_precision", row)
            for example in object_list(row["hard_examples"]):
                item = object_value(example)
                self.assertTrue(str(item.get("sha256")))
                self.assertIn("failure_reason", item)
                self.assertIn("source_dataset", item)
                self.assertIn("split", item)
                self.assertIn("generator", item)
                self.assertIn("source", item)
                self.assertIn("license", item)
                self.assertIn("citation_url", item)

    def test_validate_manifest_without_manifest_writes_fail_closed_benchmark_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp)
            fixture_root = Path("fixtures/deepfake-lens-sample")
            out = artifact_root / "image-benchmark.json"
            md_out = artifact_root / "image-benchmark.md"

            exit_code = cli_main(
                [
                    "benchmark",
                    str(fixture_root),
                    "--validate-manifest",
                    "--json-out",
                    str(out),
                    "--md-out",
                    str(md_out),
                ]
            )
            payload = json.loads(out.read_text(encoding="utf-8"))
            markdown = md_out.read_text(encoding="utf-8")

        validation = object_value(payload["manifest_validation"])
        rows = [object_value(row) for row in object_list(payload["rows"])]
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["claim_ceiling"], "not-claimable")
        self.assertFalse(bool(validation["valid"]))
        self.assertIn("missing_media_type", string_list(validation["blocker_codes"]))
        self.assertIn("missing_license", string_list(validation["blocker_codes"]))
        self.assertIn("missing_citation_url", string_list(validation["blocker_codes"]))
        self.assertTrue(str(payload["manifest_path"]).endswith(".auto-manifest.json"))
        self.assertTrue(rows)
        self.assertTrue(markdown.startswith("# Deepfake Lens Benchmark"))
        for row in rows:
            self.assertEqual(row["claim_ceiling"], "not-claimable")
            self.assertEqual(object_value(row["quality_gate"])["status"], "blocked")

    def test_image_claim_boundary_blocks_when_l3_metrics_are_below_gate(self) -> None:
        from deepfake_lens.image_detector_candidates import image_claim_evidence_boundaries

        boundary = image_claim_evidence_boundaries(
            120,
            120,
            auroc=0.74,
            average_precision=0.74,
            false_positive_rate=0.0,
            false_negative_rate=1.0,
            expected_calibration_error=0.49,
        )

        self.assertEqual(boundary["l3_status"], "blocked")
        self.assertIn("auroc_below_0_75", string_list(boundary["blocked_reasons"]))
        self.assertIn("average_precision_below_0_75", string_list(boundary["blocked_reasons"]))
        self.assertEqual(boundary["claim_level"], "sample-only")
        self.assertIn("false_negative_rate_above_0_20", string_list(object_value(boundary["l4"])["blockers"]))

    def test_image_l4_boundary_requires_500_500_and_all_metric_gates(self) -> None:
        from deepfake_lens.image_detector_candidates import image_claim_evidence_boundaries

        blocked = image_claim_evidence_boundaries(
            499,
            500,
            auroc=0.89,
            average_precision=0.89,
            false_positive_rate=0.06,
            false_negative_rate=0.21,
            expected_calibration_error=0.06,
        )
        eligible = image_claim_evidence_boundaries(
            500,
            500,
            auroc=0.90,
            average_precision=0.90,
            false_positive_rate=0.05,
            false_negative_rate=0.20,
            expected_calibration_error=0.05,
        )

        blocked_l4 = object_value(blocked["l4"])
        eligible_l4 = object_value(eligible["l4"])
        self.assertEqual(blocked_l4["status"], "blocked")
        self.assertIn("heldout_positive_count_below_500", string_list(blocked_l4["blockers"]))
        self.assertIn("auroc_below_0_90", string_list(blocked_l4["blockers"]))
        self.assertIn("average_precision_below_0_90", string_list(blocked_l4["blockers"]))
        self.assertIn("false_positive_rate_above_0_05", string_list(blocked_l4["blockers"]))
        self.assertIn("false_negative_rate_above_0_20", string_list(blocked_l4["blockers"]))
        self.assertIn("expected_calibration_error_above_0_05", string_list(blocked_l4["blockers"]))
        self.assertEqual(eligible_l4["status"], "eligible_for_review")
        self.assertEqual(eligible["claim_level"], "l4-evidence-present-review-required")

    def test_image_benchmark_pack_builder_covers_modes_sources_and_robustness(self) -> None:
        from deepfake_lens.datasets import ROBUSTNESS_TRANSFORMS
        from deepfake_lens.image_benchmark_pack import (
            REQUIRED_IMAGE_EVALUATION_MODES,
            REQUIRED_IMAGE_GENERATOR_FAMILIES,
            build_image_benchmark_pack,
        )

        with tempfile.TemporaryDirectory() as tmp:
            pack = build_image_benchmark_pack(Path(tmp) / "image-pack")
            root = Path(str(pack["root"]))
            manifest = Path(str(pack["manifest_path"]))
            profiles = object_value(pack["profiles"])
            external_profile = Path(str(profiles["external_model_profile"]))
            calibrated_profile = Path(str(profiles["calibrated_fusion_profile"]))
            candidate_matrix = object_value(pack["image_detector_candidate_matrix"])
            external_out = root / "external-only.json"
            benchmark_out = root / "benchmark.json"
            validation_out = root / "manifest-validation.json"
            md_out = root / "benchmark.md"

            self.assertEqual(set(REQUIRED_IMAGE_EVALUATION_MODES), set(string_list(pack["evaluation_modes"])))
            self.assertEqual(set(REQUIRED_IMAGE_GENERATOR_FAMILIES), set(string_list(pack["generator_families"])))
            for artifact in [manifest, external_profile, calibrated_profile]:
                self.assertTrue(artifact.exists(), artifact)

            external_exit_code = cli_main(
                [
                    "benchmark",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "test",
                    "--pixel-modes",
                    "off",
                    "--model-path",
                    str(external_profile),
                    "--json-out",
                    str(external_out),
                ]
            )
            external_payload = json.loads(external_out.read_text(encoding="utf-8"))
            external_rows = [object_value(row) for row in object_list(external_payload["rows"])]
            sidecar_row = next(row for row in external_rows if str(row["profile_id"]) == "wave4-controlled-sidecar")

            exit_code = cli_main(
                [
                    "benchmark",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--validate-manifest",
                    "--manifest-validation-out",
                    str(validation_out),
                    "--split",
                    "test",
                    "--pixel-modes",
                    "off,fast",
                    "--model-path",
                    str(external_profile),
                    "--fusion-profile",
                    str(calibrated_profile),
                    "--auto-threshold",
                    "--target-fpr",
                    "0.05",
                    "--robustness",
                    "--json-out",
                    str(benchmark_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            payload = json.loads(benchmark_out.read_text(encoding="utf-8"))
            markdown = md_out.read_text(encoding="utf-8")

        rows = [object_value(row) for row in object_list(payload["rows"])]
        ensemble = object_value(payload["image_detector_ensemble"])
        metric_delta = object_value(payload["metric_delta"])
        generator_confusion = object_value(payload["per_generator_confusion"])
        hard_misses = object_value(payload["hard_misses"])
        evidence_boundaries = object_value(payload["claim_evidence_boundaries"])
        weak_family_recall = object_value(payload["weak_family_recall"])
        self.assertEqual(external_exit_code, 0)
        self.assertGreaterEqual(
            set(string_list(candidate_matrix["candidate_keys"])),
            {
                "capcheck-ai-image-hf",
                "dima806-ai-vs-real-image-hf",
                "safe-ai-generated-image-detector",
                "aide-iclr-2025",
                "rigid-training-free-image-detector",
            },
        )
        self.assertGreater(float(str(sidecar_row["false_positive_rate"])), 0.0)
        self.assertGreater(float(str(sidecar_row["false_negative_rate"])), 0.0)
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["claim_ceiling"], "sample-only")
        self.assertEqual(evidence_boundaries["l3_status"], "blocked")
        self.assertEqual(evidence_boundaries["l4_status"], "blocked")
        blocked_reasons = string_list(evidence_boundaries["blocked_reasons"])
        self.assertIn("heldout_positive_count_below_100", blocked_reasons)
        self.assertIn("heldout_negative_count_below_100", blocked_reasons)
        weak_rows = [object_value(row) for row in object_list(weak_family_recall["rows"])]
        weak_labels = {str(row["family"]) for row in weak_rows}
        self.assertGreaterEqual(
            weak_labels,
            {"CycleGAN", "GLIDE", "WhichFaceIsReal", "DALL-E 3", "ADM", "StarGAN", "VQDM", "StyleGAN2", "DALL-E 2", "BigGAN"},
        )
        self.assertFalse(bool(weak_family_recall["claimable_l4_candidate"]))
        self.assertEqual(payload["split_leakage_status"], "pass")
        self.assertTrue(set(REQUIRED_IMAGE_GENERATOR_FAMILIES) <= set(string_list(payload["supported_generator_families"])))
        expected_samples = len(REQUIRED_IMAGE_GENERATOR_FAMILIES) + (2 * len(ROBUSTNESS_TRANSFORMS))
        self.assertEqual({expected_samples}, {row.get("samples") for row in rows})
        for row in rows:
            source_metrics = object_value(row["per_source_label"])
            self.assertTrue(set(REQUIRED_IMAGE_GENERATOR_FAMILIES) <= set(source_metrics))
            self.assertTrue(set(ROBUSTNESS_TRANSFORMS) <= set(string_list(row["robustness_transforms"])))
            self.assertTrue(set(ROBUSTNESS_TRANSFORMS) <= set(object_value(row["robustness"])))
        self.assertEqual(ensemble["heuristic_lane_role"], "weak_supporting_lane")
        self.assertEqual(ensemble["default_candidate_lane"], "calibrated_fusion_profile")
        self.assertFalse(ensemble["claimable_without_manifest_gate"])
        self.assertEqual(ensemble["abstention_policy"], "fail_closed_on_missing_or_disagreement")
        self.assertFalse(ensemble["claimable_when_models_missing_or_disagree"])
        self.assertIn("missing model", " ".join(string_list(ensemble["promotion_blockers"])).lower())
        self.assertIn("disagreement", " ".join(string_list(ensemble["promotion_blockers"])).lower())
        self.assertEqual(metric_delta["baseline_lane"], "metadata_core_heuristic")
        self.assertEqual(metric_delta["candidate_lane"], "calibrated_fusion_profile")
        self.assertIn("recall_delta", metric_delta)
        self.assertIn("average_precision_delta", metric_delta)
        self.assertFalse(metric_delta["claimable_metric_delta"])
        self.assertTrue(set(REQUIRED_IMAGE_GENERATOR_FAMILIES) <= set(generator_confusion))
        for matrix in generator_confusion.values():
            confusion = object_value(matrix)
            self.assertIn("false_negative", confusion)
            self.assertIn("false_positive", confusion)
        self.assertTrue(object_list(hard_misses["false_negative"]))
        self.assertIsInstance(object_list(hard_misses["false_positive"]), list)
        for group in ["false_negative", "false_positive"]:
            for example in object_list(hard_misses[group]):
                self.assertTrue(str(object_value(example)["sha256"]))
        self.assertIn("## Per-Generator Metrics", markdown)
        self.assertIn("## Weak-Family Recall", markdown)
        for label in REQUIRED_IMAGE_GENERATOR_FAMILIES:
            self.assertIn(label, markdown)


def _write_image_fixture(root: Path, manifest: Path) -> None:
    records: list[dict[str, object]] = []
    for index, (label, value, source_label) in enumerate(
        [
            ("ai", 240, "stable-diffusion-fixture"),
            ("ai", 245, "stable-diffusion-fixture"),
            ("real", 8, "real-camera"),
            ("real", 12, "real-camera"),
        ]
    ):
        path = root / "image" / "held-out" / label / f"{label}-{index}.png"
        _write_rgb_png(path, value)
        records.append(
            {
                "path": str(path.relative_to(root)),
                "media_type": "image",
                "label": label,
                "split": "held-out",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "source_label": source_label,
                "source_dataset": "task7-fixture",
                "license": "CC-BY-4.0",
                "citation_url": "https://example.test/task7-image",
                "label_source": "official_manifest",
            }
        )
    manifest.write_text(json.dumps({"records": records}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_rgb_png(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    width = 8
    height = 8
    raw = b"".join(b"\x00" + bytes([value, value, value]) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    payload = b"\x89PNG\r\n\x1a\n"
    payload += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    payload += chunk(b"IDAT", zlib.compress(raw))
    payload += chunk(b"IEND", b"")
    path.write_bytes(payload)


if __name__ == "__main__":
    unittest.main()
