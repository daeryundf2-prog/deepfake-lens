from __future__ import annotations

import json
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import cast

from deepfake_lens.cli import main as cli_main
from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.datasets import write_manifest
from deepfake_lens.source_model import (
    evaluate_source_attribution_model,
    train_source_attribution_model,
    write_source_attribution_model,
)


class DeepfakeLensSourceTask12Test(unittest.TestCase):
    def test_source_eval_reports_candidate_policy_for_known_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, model_path = _source_fixture(root)

            evaluation = evaluate_source_attribution_model(root, model_path, manifest_path=manifest, split="test")
            flux_row = _row_for_expected(evaluation, "flux-bfl")

            self.assertIn("source_claim_policy", evaluation)
            self.assertIn("source_thresholds", evaluation)
            record = _object_field(evaluation, "source_evaluation_record")
            self.assertIn("top1_accuracy", record)
            self.assertIn("top3_accuracy", record)
            self.assertIn("macro_f1", record)
            self.assertIn("unknown_recall", record)
            self.assertIn("false_attribution_rate", record)
            self.assertIn("calibration", record)
            self.assertIn("abstention_coverage", record)
            open_set_classes = _object_field(evaluation, "open_set_classes")
            self.assertIn("flux-bfl", _string_rows(open_set_classes, "known"))
            self.assertIn("midjourney-niji", _string_rows(open_set_classes, "unknown_open_set"))
            abstention_gate = _object_field(evaluation, "abstention_gate")
            self.assertIn("thresholds", abstention_gate)
            self.assertIn("coverage_curve", abstention_gate)
            robustness_transforms = _object_field(evaluation, "robustness_transforms")
            self.assertGreater(len(_string_rows(robustness_transforms, "declared")), 0)
            self.assertTrue(robustness_transforms["report_required_for_source_attribution"])
            scope = _object_field(evaluation, "evaluation_scope")
            self.assertEqual(scope["training_split_filter"], ["train"])
            self.assertEqual(scope["evaluation_split_filter"], ["test"])
            self.assertFalse(scope["resubstitution"])
            self.assertEqual(flux_row["source_decision"], "known_source_candidate")
            self.assertIn("model estimate", str(flux_row["claim_wording"]))
            candidates = _candidate_rows(flux_row)
            self.assertGreater(len(candidates), 0)
            self.assertIn("score", candidates[0])
            self.assertIn("threshold", candidates[0])
            self.assertIn("evidence_basis", candidates[0])
            self.assertIn("caveat", candidates[0])

    def test_source_eval_fails_open_set_gate_when_unknown_is_forced_to_known_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, model_path = _source_fixture(root)
            profile = train_source_attribution_model(root, manifest_path=manifest, min_class_count=1, split="train")
            forced: dict[str, object] = dict(profile)
            forced["calibration"] = {"min_similarity": -1.0, "min_margin": -1.0, "per_source": {}}
            _ = model_path.write_text(json.dumps(forced, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            evaluation = evaluate_source_attribution_model(root, model_path, manifest_path=manifest, split="test")
            gate = _object_field(evaluation, "open_set_gate")
            midjourney_row = _row_for_expected(evaluation, "midjourney-niji")

            self.assertFalse(gate["passed"])
            self.assertIn("open_set_false_attribution_rate_too_high", _string_rows(gate, "blockers"))
            self.assertEqual(midjourney_row["open_set_expected"], True)
            self.assertEqual(midjourney_row["source_decision"], "known_source_candidate")
            self.assertIn("not a factual generator claim", str(midjourney_row["caveat"]))

    def test_source_eval_w7_counts_declared_known_sources_and_excludes_open_set_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, model_path = _source_fixture(root)

            evaluation = evaluate_source_attribution_model(root, model_path, manifest_path=manifest, split="test")
            gate = _object_field(evaluation, "w7_source_attribution_gate")
            per_known_source_samples = _object_field(gate, "per_known_source_samples")
            open_set_classes = _object_field(evaluation, "open_set_classes")

            self.assertEqual(set(_string_rows(evaluation, "known_sources")), set(per_known_source_samples))
            self.assertEqual(per_known_source_samples["flux-bfl"], 1)
            self.assertEqual(per_known_source_samples["ideogram"], 0)
            self.assertEqual(per_known_source_samples["real-camera"], 0)
            for unknown_label in _string_rows(open_set_classes, "unknown_open_set"):
                self.assertNotIn(unknown_label, per_known_source_samples)
            self.assertFalse(gate["source_attribution_allowed"])
            self.assertFalse(gate["exact_generator_naming_allowed"])

    def test_source_claim_disabled_when_open_set_gate_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            source_eval_path = root / "source-eval.json"
            model_card_path = root / "model-card.json"
            _ = scan_path.write_text(json.dumps(_scan_with_source_hint(), ensure_ascii=False), encoding="utf-8")
            _ = source_eval_path.write_text(json.dumps(_source_eval_with_failed_open_set(), ensure_ascii=False), encoding="utf-8")
            _ = model_card_path.write_text(json.dumps(_ready_model_card(), ensure_ascii=False), encoding="utf-8")

            policy = build_claim_policy_report(
                scan_path=scan_path,
                source_eval_path=source_eval_path,
                model_card_path=model_card_path,
            )
            claim_levels = _object_field(policy, "claim_levels")
            source_attribution = _object_field(claim_levels, "source_attribution")
            contract = _object_field(policy, "source_claim_contract")

            self.assertFalse(source_attribution["allowed"])
            self.assertEqual(policy["max_allowed_level"], "source_hint")
            self.assertEqual(contract["wording_mode"], "source_hint_only")
            self.assertFalse(contract["source_attribution_allowed"])
            self.assertFalse(contract["exact_generator_claim_allowed"])
            distinctions = _string_rows(contract, "distinctions")
            self.assertIn("metadata hint", distinctions)
            self.assertIn("verified provenance", distinctions)
            self.assertIn("source hint", distinctions)
            self.assertIn("source attribution", distinctions)
            self.assertIn("open_set_gate", "; ".join(_string_rows(contract, "blockers")))

    def test_source_eval_cli_without_model_writes_bounded_fail_closed_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "source-eval.json"
            md_out = root / "source-eval.md"

            exit_code = cli_main(["source-eval", str(root), "--out", str(out), "--md-out", str(md_out)])

            self.assertEqual(exit_code, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            policy = _object_field(payload, "source_claim_policy")
            gate = _object_field(payload, "open_set_gate")
            self.assertFalse(payload["available"])
            self.assertEqual(payload["status"], "blocked")
            self.assertFalse(policy["allowed"])
            self.assertEqual(policy["claim_ceiling"], "source_hint")
            self.assertIn("source_model_required", _string_rows(policy, "blockers"))
            self.assertFalse(gate["passed"])
            self.assertEqual(_object_rows(payload, "items"), [])
            markdown = md_out.read_text(encoding="utf-8")
            self.assertIn("Source Attribution Evaluation", markdown)
            self.assertIn("source_model_required", markdown)

    def test_source_eval_cli_with_model_preserves_evaluation_and_writes_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, model_path = _source_fixture(root)
            out = root / "source-eval.json"
            md_out = root / "source-eval.md"

            exit_code = cli_main(
                [
                    "source-eval",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--model",
                    str(model_path),
                    "--out",
                    str(out),
                    "--md-out",
                    str(md_out),
                    "--split",
                    "test",
                ]
            )

            self.assertEqual(exit_code, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertIn("source_evaluation_record", payload)
            self.assertGreater(payload["samples"], 0)
            self.assertIn("Source Attribution Evaluation", md_out.read_text(encoding="utf-8"))


def _source_fixture(root: Path) -> tuple[Path, Path]:
    for split in ("train", "test"):
        (root / split / "ai" / "flux").mkdir(parents=True)
    (root / "train" / "ai" / "ideogram").mkdir(parents=True)
    (root / "train" / "real" / "camera").mkdir(parents=True)
    (root / "test" / "ai" / "midjourney").mkdir(parents=True)
    for index in range(2):
        _write_rgb_png(
            root / "train" / "ai" / "flux" / f"flux-{index}.png",
            32,
            32,
            lambda x, y, offset=index: (244, 244, 244) if ((x + offset) // 3 + y // 3) % 2 == 0 else (18, 20, 26),
        )
        _write_rgb_png(
            root / "train" / "ai" / "ideogram" / f"ideogram-{index}.png",
            32,
            32,
            lambda x, _y, offset=index: (24, 210, 120) if ((x + offset) // 5) % 2 == 0 else (28, 42, 214),
        )
        _write_rgb_png(
            root / "train" / "real" / "camera" / f"real-{index}.png",
            32,
            32,
            lambda x, y, offset=index: (90 + ((x + offset) % 21), 94 + (y % 17), 105 + ((x + y) % 13)),
        )
    _write_rgb_png(
        root / "test" / "ai" / "flux" / "flux-test.png",
        32,
        32,
        lambda x, y: (244, 244, 244) if (x // 3 + y // 3) % 2 == 0 else (18, 20, 26),
    )
    _write_rgb_png(
        root / "test" / "ai" / "midjourney" / "midjourney-test.png",
        32,
        32,
        lambda x, y: (180, 35, 210) if (x // 5 + y // 7) % 2 == 0 else (42, 70, 120),
    )
    manifest = root / "manifest.json"
    _ = write_manifest(root, manifest)
    model_path = root / "source-model.json"
    _ = write_source_attribution_model(root, model_path, manifest_path=manifest, min_class_count=1, split="train")
    return manifest, model_path


def _write_rgb_png(path: Path, width: int, height: int, pixel_at: Callable[[int, int], tuple[int, int, int]]) -> None:
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            _ = row.extend(pixel_at(x, y))
        rows.append(bytes(row))
    compressed = zlib.compress(b"".join(rows))
    ihdr = _chunk(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
    _ = path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b""))


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return len(payload).to_bytes(4, "big") + kind + payload + b"\x00\x00\x00\x00"


def _row_for_expected(evaluation: dict[str, object], expected: str) -> dict[str, object]:
    for row in _object_rows(evaluation, "items"):
        if row.get("expected") == expected:
            return row
    raise AssertionError(f"missing expected source row: {expected}")


def _candidate_rows(row: dict[str, object]) -> list[dict[str, object]]:
    return _object_rows(row, "top_candidates")


def _object_rows(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} must be a list")
    return [cast(dict[str, object], item) for item in cast(list[object], value) if isinstance(item, dict)]


def _object_field(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} must be an object")
    return cast(dict[str, object], value)


def _string_rows(payload: dict[str, object], key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} must be a list")
    return [str(item) for item in cast(list[object], value)]


def _scan_with_source_hint() -> dict[str, object]:
    return {
        "schema_version": "deepfake-lens-scan-v1",
        "items": [
            {
                "path": "/tmp/sidecar-hint.png",
                "status": "analyzed",
                "result": {
                    "is_ai": True,
                    "ai_score": 82,
                    "content_class": "ai_generated",
                    "source_guess": {
                        "label": "Midjourney",
                        "confidence": "medium",
                        "evidence_kind": "metadata_sidecar",
                    },
                    "content_provenance": {
                        "status": "present_unverified",
                        "generator": "Midjourney",
                        "evidence_kind": "metadata_sidecar",
                    },
                },
            }
        ],
    }


def _source_eval_with_failed_open_set() -> dict[str, object]:
    return {
        "available": True,
        "samples": 64,
        "evaluation_scope": {"resubstitution": False},
        "metrics": {
            "top1_accuracy": 0.91,
            "classified_rate": 0.94,
            "open_set_false_attribution_rate": 0.0,
            "open_set_unknown_recall": 1.0,
        },
        "calibration_metrics": {"expected_calibration_error": 0.02},
        "open_set_gate": {
            "passed": False,
            "blockers": ["open_set_gate_failed_by_unknown_acceptance"],
        },
        "heldout_claim_gate": {
            "source_attribution_allowed": True,
            "max_allowed_claim": "source_attribution",
            "blockers": [],
            "robustness_transform_report": {
                "available": True,
                "passed": True,
                "passing_transform_count": 2,
                "blockers": [],
            },
        },
        "source_claim_policy": {"allowed": True},
    }


def _ready_model_card() -> dict[str, object]:
    return {
        "model": {
            "ready": True,
            "ready_blockers": [],
        },
        "claims": {
            "allowed": ["source_attribution"],
            "forbidden": [],
        },
    }
