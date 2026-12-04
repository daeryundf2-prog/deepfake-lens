from __future__ import annotations

import subprocess
import unittest
from contextlib import ExitStack
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import final
from unittest.mock import patch

from scripts.headed_agbrowse_qa_runtime import listener_pids
from scripts.headed_agbrowse_qa_session import cleanup_session
from scripts.headed_agbrowse_qa_types import QaCommandError
from scripts.headed_agbrowse_qa_types import QaConfig


class HeadedAgbrowseQaTask9CleanupTest(unittest.TestCase):
    def test_listener_probe_fails_closed_when_lsof_hangs(self) -> None:
        with patch(
            "scripts.headed_agbrowse_qa_runtime.subprocess.run",
            side_effect=subprocess.TimeoutExpired(["lsof"], 5),
        ) as run:
            with self.assertRaises(RuntimeError, msg="hung lsof must not look idle"):
                _ = listener_pids(19222)

        self.assertEqual(run.call_args.kwargs["timeout"], 5)

    def test_cleanup_does_not_stop_foreign_listener_or_session(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root, home = cleanup_paths(temp_dir)
            runner = RecordingRunner()
            with patch(
                "scripts.headed_agbrowse_qa_session.listener_pids",
                side_effect=((444,), (555,), (444,), (555,)),
            ), patch(
                "scripts.headed_agbrowse_qa_session.process_owns_browser_session",
                return_value=False,
            ), patch("scripts.headed_agbrowse_qa_session.port_listens", return_value=True):
                receipt = cleanup_session(config(root), runner, None, home)

            self.assertEqual(runner.commands, [])
            self.assertTrue(home.exists())
            self.assertFalse(receipt["passed"])
            self.assertIn("app-listener-not-owned", failure_text(receipt))
            self.assertIn("cdp-listener-not-owned", failure_text(receipt))

    def test_cleanup_records_hung_cdp_probe_without_running_stop(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root, home = cleanup_paths(temp_dir)
            runner = RecordingRunner()
            with patch(
                "scripts.headed_agbrowse_qa_session.listener_pids",
                side_effect=((), (777,), (), (777,)),
            ), patch(
                "scripts.headed_agbrowse_qa_session.process_owns_browser_session",
                side_effect=RuntimeError("process ownership probe timeout: pid 777"),
            ), patch("scripts.headed_agbrowse_qa_session.port_listens", return_value=True):
                receipt = cleanup_session(config(root), runner, None, home)

            self.assertEqual(runner.commands, [])
            self.assertIn("process ownership probe timeout: pid 777", failure_text(receipt))
            self.assertTrue((root / "cleanup-receipt.json").is_file())

    def test_cleanup_rejects_misleading_stop_success_when_listener_remains(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root, home = cleanup_paths(temp_dir)
            runner = RecordingRunner(output="browser stopped successfully")
            with owned_processes_after_cleanup(cdp_after=(888,)):
                receipt = cleanup_session(config(root), runner, None, home)

            self.assertEqual(runner.commands, [["agbrowse", "stop"]])
            self.assertFalse(receipt["passed"])
            self.assertIn("cdp-listeners-remain", failure_text(receipt))

    def test_cleanup_records_stop_timeout_and_preserves_dirty_worktree_file(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root, home = cleanup_paths(temp_dir)
            dirty = root / "dirty-user-change.txt"
            _ = dirty.write_text("keep me\n", encoding="utf-8")
            runner = RecordingRunner(error=QaCommandError("command timeout (1s): agbrowse stop"))
            with owned_processes_after_cleanup():
                receipt = cleanup_session(config(root), runner, None, home)

            self.assertFalse(receipt["passed"])
            self.assertIn("agbrowse-stop-failed", failure_text(receipt))
            self.assertEqual(dirty.read_text(encoding="utf-8"), "keep me\n")
            self.assertTrue((root / "cleanup-receipt.json").is_file())

    def test_cleanup_owned_happy_path_checks_stop_and_removes_home(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root, home = cleanup_paths(temp_dir)
            runner = RecordingRunner()
            with owned_processes_after_cleanup():
                receipt = cleanup_session(config(root), runner, None, home)

            self.assertTrue(receipt["passed"])
            self.assertEqual(runner.commands, [["agbrowse", "stop"]])
            self.assertFalse(home.exists())
            self.assertEqual(receipt["failureReasons"], [])


@final
class RecordingRunner:
    def __init__(self, output: str = "stopped", error: QaCommandError | None = None) -> None:
        self.output = output
        self.error = error
        self.commands: list[list[str]] = []

    def run(self, command: list[str], artifact: Path | None = None) -> str:
        _ = artifact
        self.commands.append(command)
        if self.error is not None:
            raise self.error
        return self.output


def cleanup_paths(temp_dir: str) -> tuple[Path, Path]:
    root = Path(temp_dir)
    home = root / "deepfake-lens-t9-agbrowse-owned"
    home.mkdir()
    return root, home


def config(root: Path) -> QaConfig:
    return QaConfig("http://127.0.0.1", 18765, 19222, root, "ko", root, root, 60000)


@contextmanager
def owned_processes_after_cleanup(
    cdp_after: tuple[int, ...] = (),
) -> Iterator[None]:
    with ExitStack() as stack:
        _ = stack.enter_context(patch(
            "scripts.headed_agbrowse_qa_session.listener_pids",
            side_effect=((), (888,), (), cdp_after),
        ))
        _ = stack.enter_context(patch(
            "scripts.headed_agbrowse_qa_session.process_owns_browser_session",
            return_value=True,
        ))
        _ = stack.enter_context(patch(
            "scripts.headed_agbrowse_qa_session.port_listens",
            side_effect=(False, bool(cdp_after)),
        ))
        yield


def failure_text(receipt: dict[str, object]) -> str:
    return str(receipt["failureReasons"])
