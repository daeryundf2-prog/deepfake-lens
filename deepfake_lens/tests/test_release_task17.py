from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens import release as release_module
from deepfake_lens.security import build_security_check


class ReleaseTask17Test(unittest.TestCase):
    def test_enabled_profile_requires_model_and_dataset_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "artifacts" / "model-profiles"
            profile_dir.mkdir(parents=True)
            profile_path = profile_dir / "enabled-runtime-profile.json"
            profile = {
                "type": "deepfake-lens-runtime-profile-v1",
                "name": "Complete except cards",
                "candidate_key": "complete-except-cards",
                "enabled": True,
                "profile_status": "enabled",
                "source_url": "https://example.invalid/model",
                "license": "Apache-2.0",
                "checkpoint_sha256": "0" * 64,
                "redistribution": "allowed",
                "install_mode": "bundled",
                "commercial_use": "allowed",
            }
            profile_path.write_text(json.dumps(profile), encoding="utf-8")

            evidence = release_module._profile_inventory_evidence(root)

            self.assertFalse(evidence["ready"])
            blockers = "\n".join(_strings(evidence["blockers"]))
            self.assertIn("missing required field: model_card_path", blockers)
            self.assertIn("missing required field: dataset_card_path", blockers)

            model_card = profile_dir / "enabled-model-card.json"
            dataset_card = profile_dir / "enabled-dataset-card.json"
            model_card.write_text(json.dumps({"version": "deepfake-lens-model-data-card-v1"}), encoding="utf-8")
            dataset_card.write_text(json.dumps({"version": "deepfake-lens-dataset-card-v1"}), encoding="utf-8")
            profile["model_card_path"] = str(model_card)
            profile["dataset_card_path"] = str(dataset_card)
            profile_path.write_text(json.dumps(profile), encoding="utf-8")

            complete = release_module._profile_inventory_evidence(root)

            self.assertTrue(complete["ready"])
            self.assertEqual(_strings(complete["blockers"]), [])

    def test_docs_and_security_privacy_evidence_are_release_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs_dir = root / "docs"
            docs_dir.mkdir(parents=True)
            docs = release_module._docs_evidence(root)
            self.assertFalse(docs["ready"])
            self.assertIn("docs/deepfake-lens-privacy-guide.md", _strings(docs["missing"]))

            for relative in release_module.REQUIRED_GUIDE_FILES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("guide\n", encoding="utf-8")
            docs = release_module._docs_evidence(root)
            self.assertTrue(docs["ready"])

            security = release_module._security_privacy_evidence(root)
            self.assertFalse(security["ready"])
            self.assertIn("security-check artifact is missing", _strings(security["blockers"]))

            security_path = root / "artifacts" / "security-check.json"
            security_path.parent.mkdir(parents=True)
            security_path.write_text(
                json.dumps(
                    {
                        "version": "security-check-v1",
                        "passed": True,
                        "checks": [{"name": "web binds localhost by default", "passed": True}],
                        "findings": [],
                    }
                ),
                encoding="utf-8",
            )
            security = release_module._security_privacy_evidence(root)
            self.assertTrue(security["ready"])

    def test_security_check_covers_web_binding_and_external_command_templates(self) -> None:
        root = Path(__file__).resolve().parents[2]

        payload = build_security_check(root)

        checks = _checks_by_name(payload["checks"])
        self.assertTrue(checks["web binds localhost by default"])
        self.assertTrue(checks["external model commands are trusted opt-in only"])


def _strings(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def _checks_by_name(value: object) -> dict[str, bool]:
    if not isinstance(value, list):
        return {}
    checks = {}
    for item in value:
        if not isinstance(item, dict):
            continue
        checks[str(item.get("name", ""))] = bool(item.get("passed"))
    return checks


if __name__ == "__main__":
    unittest.main()
