from __future__ import annotations

import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import cast

from deepfake_lens.calibration import threshold_operating_points
from deepfake_lens.calibration_v2 import (
    bootstrap_confidence_intervals,
    build_conformal_abstention_policy,
)
from deepfake_lens.fusion import calibrate_fusion_profile
from deepfake_lens.fusion_claims import build_fusion_claim_policy


class CalibrationFusionWave10Test(unittest.TestCase):
    def test_operating_points_and_bootstrap_cover_wave10_contract(self) -> None:
        scores = [(92, True), (88, True), (83, True), (77, True)] * 3
        scores.extend([(12, False), (18, False), (24, False), (31, False)] * 3)

        operating_points = threshold_operating_points(scores)
        intervals = bootstrap_confidence_intervals(scores, 67, iterations=20)

        self.assertEqual(
            [point["target_false_positive_rate"] for point in operating_points],
            [0.10, 0.05, 0.02],
        )
        for key in (
            "recall_95ci",
            "false_positive_rate_95ci",
            "false_negative_rate_95ci",
            "auroc_95ci",
            "average_precision_95ci",
            "equal_error_rate_95ci",
        ):
            self.assertIn(key, intervals)

    def test_conformal_abstention_records_all_review_reasons(self) -> None:
        policy = build_conformal_abstention_policy(
            confidence_intervals={"status": "computed", "recall_95ci": (0.20, 0.86)},
            conflicts=["provenance_conflict"],
            low_margin=True,
            out_of_distribution=True,
            model_runtime_gaps=["external_model_unavailable"],
        )

        self.assertTrue(policy["required"])
        self.assertEqual(policy["abstain_state"], "manual_review")
        reasons_value = policy["reasons"]
        self.assertIsInstance(reasons_value, list)
        reasons = {str(item) for item in cast(list[object], reasons_value) if isinstance(item, str)}
        self.assertIn("low_margin", reasons)
        self.assertIn("out_of_distribution", reasons)
        self.assertIn("provenance_conflict", reasons)
        self.assertIn("model_runtime_gap:external_model_unavailable", reasons)
        self.assertIn("recall_95ci_too_wide", reasons)

    def test_fusion_claim_policy_blocks_recall_gain_when_fpr_target_is_violated(self) -> None:
        policy = build_fusion_claim_policy(
            metrics={"recall": 0.99, "false_positive_rate": 0.12},
            target_false_positive_rate=0.05,
            manual_review={"required": False, "reasons": []},
        )

        self.assertFalse(policy["raise_claim_strength_allowed"])
        blockers_value = policy["blockers"]
        self.assertIsInstance(blockers_value, list)
        blockers = {str(item) for item in cast(list[object], blockers_value) if isinstance(item, str)}
        self.assertIn("fpr_target_violation", blockers)
        self.assertEqual(policy["claim_ceiling"], "L2")

    def test_missing_external_model_profile_forces_manual_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            records = _write_dataset(root)
            _ = manifest.write_text(json.dumps({"records": records}, sort_keys=True), encoding="utf-8")

            report = calibrate_fusion_profile(
                root,
                pixel_mode="off",
                model_path=root / "missing-model.json",
                manifest_path=manifest,
                target_false_positive_rate=0.05,
            )

        manual_review = report["manual_review"]
        self.assertIsInstance(manual_review, dict)
        reasons_value = cast(dict[str, object], manual_review)["reasons"]
        self.assertIsInstance(reasons_value, list)
        reasons = {str(item) for item in cast(list[object], reasons_value) if isinstance(item, str)}
        self.assertIn("model_runtime_gap:unavailable", reasons)
        claim_policy = report["claim_strength_policy"]
        self.assertIsInstance(claim_policy, dict)
        self.assertFalse(cast(dict[str, object], claim_policy)["raise_claim_strength_allowed"])


def _write_dataset(root: Path) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for label, color in (("ai", 220), ("real", 30)):
        for index in range(2):
            path = root / label / f"{label}-{index}.png"
            _write_png(path, color)
            records.append({"path": str(path), "label": label, "split": "val"})
    return records


def _write_png(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = b"".join(b"\x00" + bytes([value, value, value]) for _ in range(4))
    ihdr = struct.pack(">IIBBBBB", 1, 4, 8, 2, 0, 0, 0)
    payload = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    _ = path.write_bytes(payload)


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
