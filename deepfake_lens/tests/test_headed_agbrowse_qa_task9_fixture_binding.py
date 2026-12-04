from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from deepfake_lens.tests.test_headed_agbrowse_qa_task9_evidence import (
    seed_declared_bundle,
)
from scripts.headed_agbrowse_qa_core import run_qa
from scripts.headed_agbrowse_qa_evidence_bundle import (
    validate_current_run_bundle,
    write_current_run_manifest,
)
from scripts.headed_agbrowse_qa_input_binding import (
    capture_input_binding,
    verify_capture_input_binding,
)
from scripts.headed_agbrowse_qa_types import QaConfig
from scripts.headed_agbrowse_qa_types import CommandRunner


VIEWPORTS = ((375, 812),)


class HeadedAgbrowseQaTask9FixtureBindingTest(unittest.TestCase):
    def test_capture_binding_hashes_fixture_content_inventory_and_configuration(
        self,
    ) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            (fixture / "nested").mkdir(parents=True)
            (fixture / "sample.jpg").write_bytes(b"sample")
            (fixture / "nested" / "sample.json").write_text(
                '{"candidate": true}\n', encoding="utf-8"
            )

            binding = capture_input_binding(config(root, fixture))

            fixture_state = mapping(binding["fixture"])
            inventory = fixture_state["inventory"]
            self.assertEqual(
                [mapping(row)["path"] for row in list_value(inventory)],
                ["nested/sample.json", "sample.jpg"],
            )
            self.assertEqual(fixture_state["inventorySha256"], digest(fixture_state["inventory"]))
            self.assertEqual(
                binding["configurationSha256"], digest(binding["configuration"])
            )
            self.assertTrue(str(mapping(list_value(inventory)[0])["sha256"]))

    def test_capture_binding_is_content_deterministic_across_mtime_changes(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            fixture.mkdir()
            source = fixture / "sample.jpg"
            source.write_bytes(b"sample")
            settings = config(root, fixture)

            before = capture_input_binding(settings)
            os.utime(source, ns=(1, 1))
            after = capture_input_binding(settings)

            self.assertEqual(before, after)

    def test_manifest_source_state_digest_is_content_deterministic(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            source = repo / "deepfake_lens" / "sample.py"
            source.parent.mkdir(parents=True)
            source.write_text("CONTRACT = 'stable'\n", encoding="utf-8")
            evidence_dir = root / "evidence"
            seed_declared_bundle(evidence_dir)

            write_current_run_manifest(evidence_dir, repo, VIEWPORTS)
            first = json.loads(
                (evidence_dir / "manifest.json").read_text(encoding="utf-8")
            )
            os.utime(source, ns=(1, 1))
            write_current_run_manifest(evidence_dir, repo, VIEWPORTS)
            second = json.loads(
                (evidence_dir / "manifest.json").read_text(encoding="utf-8")
            )

            self.assertEqual(first["sourceState"], second["sourceState"])
            self.assertEqual(
                first["sourceStateSha256"], second["sourceStateSha256"]
            )

    def test_verify_capture_binding_rejects_fixture_change_after_cleanup(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            fixture.mkdir()
            source = fixture / "sample.jpg"
            source.write_bytes(b"before")
            before = capture_input_binding(config(root, fixture))
            source.write_bytes(b"after")

            verification = verify_capture_input_binding(config(root, fixture), before)

            self.assertFalse(verification["passed"])
            self.assertIn("fixture-input-mismatch", list_value(verification["failures"]))
            self.assertIn("afterCleanup", verification)

    def test_verify_capture_binding_rejects_configuration_change_after_cleanup(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "sample.jpg").write_bytes(b"sample")
            before = capture_input_binding(config(root, fixture))
            changed = QaConfig(
                "http://127.0.0.1",
                18765,
                19222,
                root / "evidence",
                "en",
                fixture,
                root,
                60000,
            )

            verification = verify_capture_input_binding(changed, before)

            self.assertFalse(verification["passed"])
            self.assertIn(
                "configuration-input-mismatch", list_value(verification["failures"])
            )

    def test_manifest_v3_revalidates_fixture_binding_after_cleanup(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "sample.jpg").write_bytes(b"before")
            settings = config(root, fixture)
            before = capture_input_binding(settings)
            verification = verify_capture_input_binding(settings, before)
            evidence = {
                "beforeLaunch": before,
                "afterCleanup": verification["afterCleanup"],
                "verifiedUnchangedAfterCleanup": verification["passed"],
                "verificationFailures": verification["failures"],
            }
            evidence_dir = root / "evidence"
            seed_declared_bundle(evidence_dir)
            write_current_run_manifest(
                evidence_dir,
                root,
                VIEWPORTS,
                capture_inputs=evidence,
            )

            valid_verdict = validate_current_run_bundle(
                evidence_dir, VIEWPORTS, repo_root=root
            )
            self.assertTrue(valid_verdict["passed"], valid_verdict["failures"])

            (fixture / "sample.jpg").write_bytes(b"tampered")
            verdict = validate_current_run_bundle(
                evidence_dir, VIEWPORTS, repo_root=root
            )

            self.assertFalse(verdict["passed"])
            self.assertIn(
                "capture-input-fixture-current-mismatch", list_value(verdict["failures"])
            )

    def test_run_qa_binds_inputs_before_launch_and_checks_after_cleanup(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "sample.jpg").write_bytes(b"sample")
            settings = config(root, fixture)
            events: list[str] = []

            def bind(configured: QaConfig) -> dict[str, object]:
                events.append("bind")
                return capture_input_binding(configured)

            def launch(
                configured: QaConfig, server_log: Path
            ) -> subprocess.Popen[bytes]:
                _ = configured, server_log
                events.append("launch")
                raise OSError("launch blocked for ordering test")

            def cleanup(
                configured: QaConfig,
                runner: CommandRunner,
                server: subprocess.Popen[bytes] | None,
                browser_home: Path,
            ) -> dict[str, object]:
                _ = configured, runner, server, browser_home
                events.append("cleanup")
                return {"passed": True}

            def verify(
                configured: QaConfig, before_launch: dict[str, object]
            ) -> dict[str, object]:
                _ = configured, before_launch
                events.append("verify")
                return {
                    "passed": True,
                    "failures": [],
                    "afterCleanup": {},
                }

            with patch(
                "scripts.headed_agbrowse_qa_core.capture_input_binding",
                side_effect=bind,
            ), patch(
                "scripts.headed_agbrowse_qa_core.start_server",
                side_effect=launch,
            ), patch(
                "scripts.headed_agbrowse_qa_core.cleanup_session",
                side_effect=cleanup,
            ), patch(
                "scripts.headed_agbrowse_qa_core.verify_capture_input_binding",
                side_effect=verify,
            ), patch(
                "scripts.headed_agbrowse_qa_core.validate_evidence_dir",
                return_value={"passed": True},
            ), patch(
                "scripts.headed_agbrowse_qa_core.write_current_run_manifest",
            ), patch(
                "scripts.headed_agbrowse_qa_core.validate_current_run_bundle",
                return_value={"passed": True},
            ):
                result = run_qa(settings)

            self.assertFalse(result)
            self.assertEqual(events, ["bind", "launch", "cleanup", "verify"])


def config(root: Path, fixture: Path) -> QaConfig:
    return QaConfig(
        "http://127.0.0.1",
        18765,
        19222,
        root / "evidence",
        "ko",
        fixture,
        root,
        60000,
    )


def mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def list_value(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    import hashlib

    return hashlib.sha256(encoded).hexdigest()


if __name__ == "__main__":
    unittest.main()
