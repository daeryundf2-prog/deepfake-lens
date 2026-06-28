from __future__ import annotations

import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from deepfake_lens.core import scan_directory
from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.provenance import build_content_provenance_report, inspect_content_provenance


class ProvenanceWave8Test(unittest.TestCase):
    def test_canonical_status_vocabulary_matches_scan_and_content_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "verified-synthetic.png"
            _ = image.write_bytes(_png())
            _write_official_c2pa_sidecar(image)

            single = inspect_content_provenance(image)
            aggregate = build_content_provenance_report(root)
            _, items = scan_directory(root, pixel_mode="off")

        scan_item = next(item for item in items if item.name == image.name)
        scan_result = scan_item.result
        self.assertIsNotNone(scan_result)
        if scan_result is None:
            self.fail("scan should analyze fixture image")
        scan_provenance = scan_result.content_provenance
        aggregate_item = object_value(object_list(aggregate["items"])[0])
        self.assertEqual(single["canonical_status"], "verified_synthetic")
        self.assertEqual(aggregate_item["canonical_status"], "verified_synthetic")
        self.assertEqual(scan_provenance["canonical_status"], "verified_synthetic")
        self.assertEqual(object_value(aggregate["summary"])["canonical_verified_synthetic"], 1)
        self.assertIn("gemini_synthid", object_value(single["provider_provenance_slots"]))
        self.assertIn("future_official_verifier", object_value(single["provider_provenance_slots"]))
        self.assertEqual(scan_result.score, 0)

    def test_missing_provenance_is_inconclusive_not_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "plain.png"
            _ = image.write_bytes(_png())

            report = inspect_content_provenance(image)
            aggregate = build_content_provenance_report(root)

        self.assertEqual(report["canonical_status"], "missing")
        self.assertEqual(report["absence_interpretation"], "inconclusive")
        self.assertFalse(report["human_authentic_inference_allowed"])
        self.assertNotIn("clean", json.dumps(report, ensure_ascii=False).lower())
        self.assertEqual(object_value(aggregate["summary"])["canonical_missing"], 1)


def _chunk(kind: bytes, data: bytes) -> bytes:
    payload = kind + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def _png() -> bytes:
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    return b"\x89PNG\r\n\x1a\n" + ihdr + idat + _chunk(b"IEND", b"")


def _write_official_c2pa_sidecar(path: Path) -> None:
    payload = {
        "source": "official_verifier",
        "verifier": "c2patool",
        "status": "verified",
        "verified": True,
        "claim_generator": "OpenAI Sora",
        "digital_source_type": "trainedAlgorithmicMedia",
        "trust": {"status": "trusted"},
        "signer": "CAI Test Signer",
        "command_sha256": "a" * 64,
        "raw_output_sha256": "b" * 64,
        "payload_sha256": "c" * 64,
    }
    _ = path.with_suffix(path.suffix + ".c2pa.json").write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    _ = unittest.main()
