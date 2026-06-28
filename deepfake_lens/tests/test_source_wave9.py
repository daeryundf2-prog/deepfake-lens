from __future__ import annotations

import json
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import cast

from deepfake_lens.datasets import ROBUSTNESS_TRANSFORMS
from deepfake_lens.datasets import write_manifest
from deepfake_lens.json_types import object_rows, object_value
from deepfake_lens.source_model import evaluate_source_attribution_model, write_source_attribution_model


class SourceWave9Test(unittest.TestCase):
    def test_source_eval_exposes_all_evidence_lanes_and_blocks_exact_names(self) -> None:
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
        for lane in (
            "metadata_provenance_source",
            "closed_set_pixel_source",
            "retrieval_fingerprint_gallery",
            "source_hint",
        ):
            self.assertIn(lane, lanes)

        policy = _object_field(evaluation, "source_claim_policy")
        self.assertFalse(policy["allowed"])
        self.assertEqual(policy["claim_ceiling"], "source_hint")
        first_row = _first_row(evaluation)
        row_lanes = _object_field(first_row, "source_evidence_breakdown")
        canonical_lane_order = lanes.get("canonical_lane_order")
        self.assertIsInstance(canonical_lane_order, list)
        if not isinstance(canonical_lane_order, list):
            self.fail("canonical_lane_order should be a list")
        canonical_lanes = [str(item) for item in cast(list[object], canonical_lane_order)]
        self.assertEqual(set(row_lanes), set(canonical_lanes))
        self.assertIn("top_gallery_matches", first_row)
        self.assertFalse(first_row["exact_generator_claim_allowed"])
        self.assertIn("Source hint only", str(first_row["claim_wording"]))

    def test_transform_robustness_contract_includes_metadata_removal(self) -> None:
        for required in ("center_crop_90", "social_recompress", "screenshot", "resize_50", "metadata_removed"):
            self.assertIn(required, ROBUSTNESS_TRANSFORMS)


def _first_row(evaluation: dict[str, object]) -> dict[str, object]:
    items = evaluation.get("items")
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        raise AssertionError("missing source eval rows")
    return cast(dict[str, object], items[0])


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
    _ = write_manifest(root, manifest)
    raw_manifest = cast(object, json.loads(manifest.read_text(encoding="utf-8")))
    manifest_payload = object_value(raw_manifest)
    holdout_manifest = root / "holdout.json"
    _ = holdout_manifest.write_text(
        json.dumps(
            {
                "version": manifest_payload["version"],
                "summary": {"root": str(root)},
                "records": [row for row in object_rows(manifest_payload.get("records")) if row.get("split") == "test"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    model_path = root / "source-attribution.model.json"
    _ = write_source_attribution_model(root, model_path, manifest_path=manifest, min_class_count=2, split="train")
    return manifest, holdout_manifest, model_path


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


def _object_field(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} must be an object")
    return cast(dict[str, object], value)


if __name__ == "__main__":
    _ = unittest.main()
