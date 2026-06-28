from __future__ import annotations

import json
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path

from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.datasets import write_manifest
from deepfake_lens.source_model import (
    evaluate_source_attribution_model,
    train_source_attribution_model,
    write_source_attribution_model,
)


class TestSourceGapClosure(unittest.TestCase):
    def test_exact_generator_wording_is_blocked_without_source_gate_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            source_eval_path = root / "source-eval.json"
            model_card_path = root / "model-card.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "ai_score": 88,
                                    "source_guess": {"label": "Midjourney", "confidence": "medium"},
                                    "source_attribution_label": "Midjourney",
                                    "content_provenance": {"status": "present_unverified"},
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            source_eval_path.write_text(
                json.dumps(
                    {
                        "available": True,
                        "samples": 12,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {
                            "top1_accuracy": 0.91,
                            "classified_rate": 0.83,
                            "open_set_false_attribution_rate": 0.0,
                        },
                        "calibration_metrics": {"expected_calibration_error": 0.05},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            model_card_path.write_text(
                json.dumps(
                    {"model": {"ready": True, "ready_blockers": []}, "claims": {"allowed": ["source_attribution"], "forbidden": []}},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            policy = build_claim_policy_report(
                scan_path=scan_path,
                source_eval_path=source_eval_path,
                model_card_path=model_card_path,
            )

            claim_levels = _object_field(policy, "claim_levels")
            source_attribution = _object_field(claim_levels, "source_attribution")

            self.assertEqual(policy["max_allowed_level"], "source_hint")
            self.assertFalse(source_attribution["allowed"])
            self.assertTrue(any("heldout_claim_gate" in str(item.get("reason", "")) for item in _object_list(policy, "blocked_claims")))

    def test_heldout_source_eval_records_gate_fields_and_unknown_behavior(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, holdout_manifest, model_path = _source_fixture(root)

            evaluation = evaluate_source_attribution_model(
                root,
                model_path,
                manifest_path=manifest,
                holdout_manifest_path=holdout_manifest,
            )

            gate = _object_field(evaluation, "heldout_claim_gate")
            unknown_behavior = _object_field(evaluation, "unknown_source_behavior")
            robustness = _object_field(gate, "robustness_transform_report")

            self.assertEqual(gate["version"], "source-attribution-heldout-claim-gate-v1")
            self.assertEqual(gate["max_allowed_claim"], "source_hint")
            self.assertFalse(gate["source_attribution_allowed"])
            self.assertIn("robustness_transform_report_missing", _string_list(gate, "blockers"))
            self.assertEqual(unknown_behavior["unseen_samples"], 1)
            self.assertIn("false_attribution_rate", unknown_behavior)
            self.assertIn("unknown_recall", unknown_behavior)
            self.assertFalse(robustness["available"])
            self.assertIn("top1_accuracy", _object_field(gate, "observed_metrics"))
            self.assertIn("expected_calibration_error", _object_field(gate, "observed_metrics"))

    def test_unknown_source_rows_are_rejected_or_downgraded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, holdout_manifest, model_path = _source_fixture(root)
            profile = train_source_attribution_model(root, manifest_path=manifest, min_class_count=2, split="train")
            forced: dict[str, object] = dict(profile)
            forced["calibration"] = {"min_similarity": -1.0, "min_margin": -1.0, "per_source": {}}
            model_path.write_text(json.dumps(forced, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            evaluation = evaluate_source_attribution_model(
                root,
                model_path,
                manifest_path=manifest,
                holdout_manifest_path=holdout_manifest,
            )
            gate = _object_field(evaluation, "heldout_claim_gate")
            unknown_row = _row_for_expected(evaluation, "midjourney-niji")

            self.assertFalse(gate["source_attribution_allowed"])
            self.assertEqual(unknown_row["open_set_expected"], True)
            self.assertEqual(unknown_row["claim_ceiling"], "source_hint")
            self.assertEqual(unknown_row["exact_generator_claim_allowed"], False)
            self.assertIn("source hint", str(unknown_row["claim_wording"]).lower())

    def test_source_eval_separates_evidence_lanes_and_gate_metric_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, holdout_manifest, model_path = _source_fixture(root)

            evaluation = evaluate_source_attribution_model(
                root,
                model_path,
                manifest_path=manifest,
                holdout_manifest_path=holdout_manifest,
            )

            lanes = _object_field(evaluation, "source_evidence_lanes")
            metrics = _object_field(evaluation, "metrics")
            gate = _object_field(evaluation, "heldout_claim_gate")
            observed = _object_field(gate, "observed_metrics")
            self.assertIn("metadata_provenance_hint", lanes)
            self.assertIn("closed_set_generator_family", lanes)
            self.assertIn("open_set_unknown_rejection", lanes)
            self.assertEqual(_object_field(lanes, "closed_set_generator_family")["claim_type"], "calibrated model estimate")
            self.assertEqual(_object_field(lanes, "open_set_unknown_rejection")["metric_key"], "unknown_false_accept_rate")
            for key in ("macro_f1", "false_attribution_rate", "unknown_false_accept_rate", "expected_calibration_error"):
                self.assertIn(key, metrics)
                self.assertIn(key, observed)


def _source_fixture(root: Path) -> tuple[Path, Path, Path]:
    patterns: dict[tuple[str, str], Callable[[int, int, int], tuple[int, int, int]]] = {
        ("ai", "flux"): lambda x, y, offset: (245, 245, 245) if ((x + offset) // 4 + y // 4) % 2 == 0 else (18, 20, 24),
        ("ai", "ideogram"): lambda x, _y, offset: (20, 210, 120) if ((x + offset) // 6) % 2 == 0 else (30, 40, 210),
        ("real", "camera"): lambda x, y, offset: (90 + ((x + offset) % 25), 95 + (y % 19), 105 + ((x + y) % 17)),
    }
    for (label, source), pattern in patterns.items():
        train_folder = root / "train" / label / source
        test_folder = root / "test" / label / source
        train_folder.mkdir(parents=True)
        test_folder.mkdir(parents=True)
        for index in range(2):
            _write_rgb_png(train_folder / f"{source}-train-{index}.png", 48, 48, lambda x, y, i=index, fn=pattern: fn(x, y, i))
        _write_rgb_png(test_folder / f"{source}-test.png", 48, 48, lambda x, y, fn=pattern: fn(x, y, 0))
    unknown_folder = root / "test" / "ai" / "midjourney"
    unknown_folder.mkdir(parents=True)
    _write_rgb_png(
        unknown_folder / "midjourney-test.png",
        48,
        48,
        lambda x, y: (180, 35, 210) if (x // 5 + y // 7) % 2 == 0 else (42, 70, 120),
    )
    manifest = root / "manifest.json"
    write_manifest(root, manifest)
    manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
    holdout_manifest = root / "holdout.json"
    holdout_manifest.write_text(
        json.dumps(
            {
                "version": manifest_payload["version"],
                "summary": {"root": str(root)},
                "records": [row for row in manifest_payload["records"] if row.get("split") == "test"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    model_path = root / "source-attribution.model.json"
    write_source_attribution_model(root, model_path, manifest_path=manifest, min_class_count=2, split="train")
    return manifest, holdout_manifest, model_path


def _write_rgb_png(path: Path, width: int, height: int, pixel_at: Callable[[int, int], tuple[int, int, int]]) -> None:
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend(pixel_at(x, y))
        rows.append(bytes(row))
    compressed = zlib.compress(b"".join(rows))
    ihdr = _chunk(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b""))


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return len(payload).to_bytes(4, "big") + kind + payload + b"\x00\x00\x00\x00"


def _object_field(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} must be an object")
    return {str(item_key): item_value for item_key, item_value in value.items()}


def _string_list(payload: dict[str, object], key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} must be a list")
    return [str(item) for item in value]


def _object_list(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"{key} must be a list")
    return [{str(item_key): item_value for item_key, item_value in item.items()} for item in value if isinstance(item, dict)]


def _row_for_expected(evaluation: dict[str, object], expected: str) -> dict[str, object]:
    rows = evaluation.get("items")
    if not isinstance(rows, list):
        raise AssertionError("items must be a list")
    for row in rows:
        if isinstance(row, dict) and row.get("expected") == expected:
            return {str(key): value for key, value in row.items()}
    raise AssertionError(f"missing expected source row: {expected}")
