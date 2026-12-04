from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.model_stack_profiles import (
    activate_model_stack_profile,
    write_model_stack_profile,
)


class ActivateModelStackProfileTest(unittest.TestCase):
    def _write_component_profile(self, directory: Path, key: str, *, enabled: bool) -> Path:
        path = directory / f"{key}-runtime-profile.json"
        payload = {
            "candidate_key": key,
            "runtime": "onnx",
            "enabled": enabled,
            "claim_ceiling": "L2 benchmark comparison only" if enabled else "unsupported",
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def _write_stack(self, directory: Path, components: list[tuple[str, int, bool]]) -> Path:
        specs = []
        for key, weight, enabled in components:
            self._write_component_profile(directory, key, enabled=enabled)
            specs.append(f"{directory / f'{key}-runtime-profile.json'}:{weight}")
        stack_path = directory / "stack.json"
        write_model_stack_profile(stack_path, specs, name="test stack")
        return stack_path

    def test_activate_stack_with_no_active_members_keeps_unsupported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stack_path = self._write_stack(Path(tmp), [("model-a", 2, False), ("model-b", 1, False)])
            payload = activate_model_stack_profile(stack_path)
            self.assertEqual(payload["active_member_count"], 0)
            self.assertFalse(payload["score_contribution_allowed"])
            self.assertFalse(payload["readiness_contribution_allowed"])
            self.assertEqual(payload["claim_ceiling"], "unsupported")
            self.assertEqual(payload["failure_mode"], "no_active_members")

    def test_activate_stack_with_active_members_enables_contribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stack_path = self._write_stack(Path(tmp), [("model-a", 2, True), ("model-b", 1, False)])
            payload = activate_model_stack_profile(stack_path)
            self.assertEqual(payload["active_member_count"], 1)
            self.assertTrue(payload["score_contribution_allowed"])
            self.assertTrue(payload["readiness_contribution_allowed"])
            self.assertIn("model-a", payload["active_members"])
            self.assertNotIn("model-b", payload["active_members"])

    def test_activate_stack_all_active_members(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stack_path = self._write_stack(Path(tmp), [("model-a", 3, True), ("model-b", 2, True), ("model-c", 1, True)])
            payload = activate_model_stack_profile(stack_path)
            self.assertEqual(payload["active_member_count"], 3)
            self.assertTrue(payload["score_contribution_allowed"])
            self.assertEqual(len(payload["active_members"]), 3)

    def test_activate_missing_stack_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            activate_model_stack_profile(Path("/nonexistent/stack.json"))


if __name__ == "__main__":
    unittest.main()
