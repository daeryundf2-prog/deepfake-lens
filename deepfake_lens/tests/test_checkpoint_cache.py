from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepfake_lens.checkpoint_cache import (
    CheckpointVerification,
    build_cache_status,
    checkpoint_card,
    list_cached_checkpoints,
    sha256_file,
    verify_checkpoint,
    write_cache_manifest,
)


class _TempCheckpointMixin:
    def _write_checkpoint(self, directory: Path, name: str, content: bytes) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_bytes(content)
        return path


class CheckpointCacheSha256Test(unittest.TestCase):
    def test_sha256_file_matches_hashlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.onnx"
            content = b"\x08\x06\x07hello-checkpoint"
            path.write_bytes(content)
            expected = hashlib.sha256(content).hexdigest()
            self.assertEqual(sha256_file(path), expected)


class CheckpointCacheVerifyTest(unittest.TestCase):
    def test_verify_checkpoint_missing_file_returns_failure(self) -> None:
        result = verify_checkpoint(Path("/nonexistent/path/model.onnx"), "0" * 64)
        self.assertFalse(result.verified)
        self.assertEqual(result.failure_code, "checkpoint_missing")

    def test_verify_checkpoint_invalid_expected_sha256_returns_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.onnx"
            path.write_bytes(b"checkpoint-bytes")
            result = verify_checkpoint(path, "not-a-hex-string")
            self.assertFalse(result.verified)
            self.assertEqual(result.failure_code, "invalid_expected_sha256")

    def test_verify_checkpoint_checksum_mismatch_returns_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.onnx"
            path.write_bytes(b"checkpoint-bytes")
            result = verify_checkpoint(path, "a" * 64)
            self.assertFalse(result.verified)
            self.assertEqual(result.failure_code, "checksum_mismatch")

    def test_verify_checkpoint_matching_checksum_returns_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.onnx"
            content = b"valid-checkpoint-content"
            path.write_bytes(content)
            expected = hashlib.sha256(content).hexdigest()
            result = verify_checkpoint(path, expected)
            self.assertTrue(result.verified)
            self.assertEqual(result.failure_code, "")
            self.assertEqual(result.actual_sha256, expected)


class CheckpointCacheListingTest(unittest.TestCase, _TempCheckpointMixin):
    def test_list_cached_checkpoints_returns_empty_when_cache_dir_missing(self) -> None:
        with patch("deepfake_lens.checkpoint_cache.cache_dir", return_value=Path("/nonexistent/cache/dir")):
            self.assertEqual(list_cached_checkpoints(), [])

    def test_list_cached_checkpoints_returns_files_with_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_root = Path(tmp)
            self._write_checkpoint(cache_root, "model.onnx", b"onnx-bytes")
            self._write_checkpoint(cache_root, "model2.onnx", b"onnx-bytes-2")
            with patch("deepfake_lens.checkpoint_cache.cache_dir", return_value=cache_root):
                rows = list_cached_checkpoints()
                self.assertEqual(len(rows), 2)
                paths = [r["path"] for r in rows]
                self.assertIn("model.onnx", paths)
                self.assertIn("model2.onnx", paths)
                row = next(r for r in rows if r["path"] == "model.onnx")
                self.assertEqual(row["sha256"], hashlib.sha256(b"onnx-bytes").hexdigest())
                self.assertEqual(row["bytes"], len(b"onnx-bytes"))


class CheckpointCacheCardTest(unittest.TestCase):
    def test_checkpoint_card_missing_file_returns_failure(self) -> None:
        card = checkpoint_card(Path("/nonexistent/path/model.onnx"))
        self.assertFalse(card["available"])
        self.assertEqual(card["failure_code"], "checkpoint_missing")

    def test_checkpoint_card_existing_file_returns_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.onnx"
            content = b"checkpoint-content"
            path.write_bytes(content)
            card = checkpoint_card(path)
            self.assertTrue(card["available"])
            self.assertEqual(card["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(card["bytes"], len(content))


class CheckpointCacheStatusTest(unittest.TestCase, _TempCheckpointMixin):
    def test_build_cache_status_reports_empty_when_dir_missing(self) -> None:
        with patch("deepfake_lens.checkpoint_cache.cache_dir", return_value=Path("/nonexistent/cache/dir")):
            status = build_cache_status()
            self.assertFalse(status["exists"])
            self.assertEqual(status["checkpoint_count"], 0)
            self.assertEqual(status["total_bytes"], 0)

    def test_build_cache_status_reports_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_root = Path(tmp)
            self._write_checkpoint(cache_root, "model.onnx", b"onnx-bytes")
            with patch("deepfake_lens.checkpoint_cache.cache_dir", return_value=cache_root):
                status = build_cache_status()
                self.assertTrue(status["exists"])
                self.assertEqual(status["checkpoint_count"], 1)
                self.assertEqual(status["total_bytes"], len(b"onnx-bytes"))


class CheckpointCacheManifestTest(unittest.TestCase, _TempCheckpointMixin):
    def test_write_cache_manifest_writes_json_with_checkpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_root = Path(tmp)
            self._write_checkpoint(cache_root, "model.onnx", b"onnx-bytes")
            out_path = Path(tmp) / "manifest.json"
            with patch("deepfake_lens.checkpoint_cache.cache_dir", return_value=cache_root):
                payload = write_cache_manifest(out_path)
            self.assertEqual(payload["checkpoint_count"], 1)
            self.assertTrue(out_path.is_file())


class CheckpointVerificationPayloadTest(unittest.TestCase):
    def test_to_payload_round_trips_fields(self) -> None:
        verification = CheckpointVerification(
            True,
            "/path/to/model.onnx",
            "abc123",
            "abc123",
            "",
            "",
        )
        payload = verification.to_payload()
        self.assertTrue(payload["verified"])
        self.assertEqual(payload["path"], "/path/to/model.onnx")
        self.assertEqual(payload["expected_sha256"], "abc123")
        self.assertEqual(payload["actual_sha256"], "abc123")
        self.assertEqual(payload["failure_code"], "")


if __name__ == "__main__":
    unittest.main()
