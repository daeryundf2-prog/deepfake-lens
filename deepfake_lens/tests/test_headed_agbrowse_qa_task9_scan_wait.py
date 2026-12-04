from __future__ import annotations

from collections.abc import Mapping
import unittest

from scripts.headed_agbrowse_qa_capture import scan_wait_script, wait_for_scan
from scripts.headed_agbrowse_qa_types import QaCommandError


class HeadedAgbrowseQaTask9ScanWaitTest(unittest.TestCase):
    def test_scan_wait_uses_bounded_hidden_job_evaluation_not_visible_text(self) -> None:
        script = scan_wait_script(60000)
        self.assertIn("querySelector('#job').textContent", script)
        self.assertIn("querySelectorAll('#rows tr').length", script)
        self.assertIn("candidate-count", script)
        self.assertIn("setTimeout", script)
        self.assertIn("60000", script)
        self.assertNotIn("wait-for-text", script)

    def test_scan_wait_accepts_hidden_complete_with_a_result_row(self) -> None:
        runner = ScanWaitRunner(
            {"terminal": "complete", "job": "job=local scan complete", "rows": 1, "candidateCount": 1}
        )
        state = wait_for_scan(runner, 60000)
        self.assertEqual(state["terminal"], "complete")
        self.assertEqual(state["rows"], 1)
        self.assertEqual(runner.commands[0][:2], ["agbrowse", "evaluate"])

    def test_scan_wait_rejects_error_timeout_and_partial_completion(self) -> None:
        for state in (
            {"terminal": "error", "job": "job=scan error", "rows": 0, "candidateCount": 0},
            {"terminal": "timeout", "job": "job=running", "rows": 0, "candidateCount": 0},
            {"terminal": "complete", "job": "job=complete", "rows": 0, "candidateCount": 1},
        ):
            with self.subTest(state=state), self.assertRaises(QaCommandError):
                wait_for_scan(ScanWaitRunner(state), 60000)


class ScanWaitRunner:
    state: Mapping[str, object]
    commands: list[list[str]]

    def __init__(self, state: Mapping[str, object]) -> None:
        self.state = state
        self.commands = []

    def json(self, command: list[str]) -> dict[str, object]:
        self.commands.append(command)
        return dict(self.state)
