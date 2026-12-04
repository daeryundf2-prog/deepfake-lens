from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.model_runtime_profiles import activate_runtime_profile, build_runtime_profile


class ActivateRuntimeProfileTest(unittest.TestCase):
    def _build_profile(self, tmp: Path, candidate: str = "community-forensics-vit-onnx") -> Path:
        checkpoint = tmp / f"{candidate}.onnx"
        checkpoint.write_bytes(b"\x08\x06\x07fake-onnx-bytes")
        profile_path = tmp / f"{candidate}-runtime-profile.json"
        payload = build_runtime_profile(candidate, checkpoint)
        profile_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return profile_path

    def test_activate_without_checkpoint_sha256_keeps_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = self._build_profile(Path(tmp))
            payload = activate_runtime_profile(profile_path, checkpoint_sha256="", license_accepted=True)
            self.assertFalse(payload["enabled"])
            self.assertEqual(payload["profile_status"], "candidate")
            self.assertIn("checkpoint_sha256_required", payload["activation_blockers"])

    def test_activate_without_license_keeps_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = self._build_profile(Path(tmp))
            payload = activate_runtime_profile(profile_path, checkpoint_sha256="a" * 64)
            self.assertFalse(payload["enabled"])
            self.assertEqual(payload["profile_status"], "candidate")
            self.assertIn("license_acceptance_required", payload["activation_blockers"])

    def test_activate_with_checkpoint_sha256_and_license_enables_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = self._build_profile(Path(tmp))
            payload = activate_runtime_profile(profile_path, checkpoint_sha256="a" * 64, license_accepted=True)
            self.assertTrue(payload["enabled"])
            self.assertEqual(payload["profile_status"], "available")
            self.assertEqual(payload["validation"]["status"], "profile_ready")
            self.assertNotIn("activation_blockers", payload)

    def test_activate_with_actual_sha256_from_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile_path = self._build_profile(Path(tmp))
            payload = activate_runtime_profile(profile_path, license_accepted=True)
            self.assertTrue(payload["enabled"])
            self.assertEqual(payload["profile_status"], "available")
            self.assertEqual(len(payload["checkpoint_sha256"]), 64)

    def test_activate_missing_profile_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            activate_runtime_profile(Path("/nonexistent/profile.json"))


if __name__ == "__main__":
    unittest.main()
