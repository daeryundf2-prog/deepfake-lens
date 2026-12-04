from __future__ import annotations

from collections.abc import Mapping
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.headed_agbrowse_qa_artifacts import (
    layout_failures,
    validate_claim_evidence,
    validate_language_state,
)
from scripts.headed_agbrowse_qa_capture import wait_for_scan
from scripts.headed_agbrowse_qa_types import QaCommandError
from scripts.headed_agbrowse_qa import main


class StaticRunner:
    state: Mapping[str, object]

    def __init__(self, state: Mapping[str, object]) -> None:
        self.state = state

    def json(self, command: list[str]) -> dict[str, object]:
        _ = command
        return dict(self.state)


class HeadedAgbrowseTask9ContractsTest(unittest.TestCase):
    def test_main_returns_nonzero_when_bundle_failure_makes_run_qa_false(self) -> None:
        with TemporaryDirectory() as temp_dir:
            fixture = Path(temp_dir)
            argv = [
                "--app-port", "18080",
                "--cdp-port", "19222",
                "--evidence-dir", str(fixture / "evidence"),
                "--fixture-folder", str(fixture),
            ]
            with patch("scripts.headed_agbrowse_qa.shutil.which", return_value="agbrowse"), patch(
                "scripts.headed_agbrowse_qa.run_qa", return_value=False
            ):
                exit_code = main(argv)

        self.assertNotEqual(exit_code, 0)
    def test_scan_rejects_non_completed_structured_terminal_states(self) -> None:
        states = (
            {"terminal": "complete", "jobStatus": "incomplete", "rows": 2},
            {"terminal": "complete", "jobStatus": "complete-ish", "rows": 2},
            {"terminal": "complete", "jobStatus": "error", "rows": 2},
            {"terminal": "complete", "jobStatus": "timeout", "rows": 2},
            {"terminal": "complete", "jobStatus": "complete", "rows": 0},
        )
        for state in states:
            with self.subTest(state=state), self.assertRaises(QaCommandError):
                _ = wait_for_scan(StaticRunner(state), 1_000)

    def test_scan_accepts_exact_completed_state_with_rows(self) -> None:
        state = wait_for_scan(
            StaticRunner({"terminal": "complete", "jobStatus": "complete", "rows": 1}),
            1_000,
        )
        self.assertEqual(state["jobStatus"], "complete")

    def test_mixed_negative_and_affirmative_court_ready_claim_is_rejected(self) -> None:
        verdict = validate_claim_evidence(
        {
            "bodyText": (
                "Report not court-ready until reviewed. "
                "This tool is court-ready and fully verified."
            ),
            "analysisText": "detector output requires expert review",
            "reportText": "report not court-ready until reviewed",
        }
    )

        self.assertTrue(verdict["forbiddenConfirmation"])


    def test_approved_negative_court_ready_claim_remains_valid(self) -> None:
        verdict = validate_claim_evidence(
        {
            "bodyText": (
                "Detector output requires expert review. "
                "Report not court-ready until reviewed."
            ),
            "analysisText": "detector output requires expert review",
            "reportText": "report not court-ready until reviewed",
        }
    )

        self.assertFalse(verdict["forbiddenConfirmation"])
        self.assertTrue(verdict["reportNotCourtReadyExpertReview"])


    def test_narrow_cta_rejects_unusable_dimensions(self) -> None:
        for width, height in ((1, 1), (120, 43)):
            with self.subTest(width=width, height=height):
                self.assertIn(
                    "primary-cta-unusable-at-375",
                    layout_failures(_layout(width, height)),
                )


    def test_narrow_cta_accepts_usable_touch_target(self) -> None:
        self.assertNotIn(
            "primary-cta-unusable-at-375", layout_failures(_layout(120, 44))
        )


    def test_language_validation_checks_residue_in_every_result_row(self) -> None:
        evidence = _language_state(
        "en",
        [
            {"riskCell": "high", "sourceCell": "No source clue"},
            {"riskCell": "높음", "sourceCell": "출처 단서 없음"},
        ],
    )

        failures = validate_language_state(evidence, "en")
        self.assertIn("en-row-2-korean-risk-residue", failures)
        self.assertIn("en-row-2-korean-source-residue", failures)


    def test_language_validation_accepts_all_localized_rows(self) -> None:
        cases = (
            ("en", [{"riskCell": "high", "sourceCell": "No source clue"}] * 2),
            ("ko", [{"riskCell": "높음", "sourceCell": "출처 단서 없음"}] * 2),
        )
        for language, rows in cases:
            with self.subTest(language=language):
                self.assertEqual(
                    validate_language_state(_language_state(language, rows), language),
                    (),
                )


def _language_state(language: str, rows: list[dict[str, str]]) -> dict[str, object]:
    return {
        "lang": language,
        "activeLanguage": language,
        "enPressed": "true" if language == "en" else "false",
        "koPressed": "true" if language == "ko" else "false",
        "resultRows": rows,
    }


def _layout(cta_width: int, cta_height: int) -> dict[str, object]:
    visible = {"visible": True, "inViewport": True}
    return {
        "viewport": {"width": 375, "height": 812},
        "horizontalOverflow": False,
        "primaryCta": {
            **visible,
            "rect": {"x": 0, "y": 0, "width": cta_width, "height": cta_height},
        },
        "requiredFlow": {
            key: visible
            for key in (
                "evidenceSource",
                "mediaVideoCandidates",
                "candidateSuspicion",
                "analysis",
                "verification",
                "export",
                "report",
            )
        },
        "requiredFlowVisible": True,
        "requiredFlowInViewport": True,
        "workbenchAtAGlance": {
            "decisionPanel": visible,
            "candidatePanel": visible,
        },
        "candidateAnalysisVerificationDistinct": True,
        "claims": {
            "candidateSignalExpertReview": True,
            "candidateUnvalidatedOrVerificationRequired": True,
            "exportDraft": True,
            "reportNotCourtReadyExpertReview": True,
            "forbiddenConfirmation": False,
        },
        "overlapClippingChecks": {
            "overlaps": [],
            "clipped": [],
            "pushedOffControls": [],
            "cjkClipping": [],
        },
    }
