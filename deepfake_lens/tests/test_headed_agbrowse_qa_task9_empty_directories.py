from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from deepfake_lens.tests.test_headed_agbrowse_qa_task9_evidence import (
    seed_declared_bundle,
)
from scripts.headed_agbrowse_qa_evidence_bundle import (
    validate_current_run_bundle,
    write_current_run_manifest,
)


VIEWPORTS = ((375, 812),)


class HeadedAgbrowseQaTask9EmptyDirectoriesTest(unittest.TestCase):
    def test_unexpected_empty_directories_fail_bundle(self) -> None:
        for directory_name in ("arbitrary-empty", ".hidden-empty"):
            with self.subTest(directory_name=directory_name), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                seed_declared_bundle(root)
                (root / directory_name).mkdir()
                write_current_run_manifest(root, root, VIEWPORTS)

                verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

                failures = verdict["failures"]
                self.assertIsInstance(failures, list)
                assert isinstance(failures, list)
                self.assertIn(f"unexpected:{directory_name}", failures)
                self.assertFalse(verdict["passed"])

    def test_expected_and_historical_directories_remain_accepted(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            (root / "baseline-failed").mkdir()
            (root / "static-checks").mkdir()
            write_current_run_manifest(root, root, VIEWPORTS)

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

            self.assertTrue(verdict["passed"], verdict["failures"])
            failures = verdict["failures"]
            self.assertIsInstance(failures, list)
            assert isinstance(failures, list)
            for directory_name in ("375x812", "baseline-failed", "static-checks"):
                self.assertNotIn(f"unexpected:{directory_name}", failures)


if __name__ == "__main__":
    unittest.main()
