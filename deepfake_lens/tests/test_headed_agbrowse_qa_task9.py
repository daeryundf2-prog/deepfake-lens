from __future__ import annotations

import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from deepfake_lens.claim_policy.status_contract import FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES
from scripts.headed_agbrowse_qa_artifacts import layout_failures, validate_claim_evidence
from scripts.headed_agbrowse_qa_evidence import validate_evidence_dir, validate_language_evidence
from scripts.headed_agbrowse_qa_session import cleanup_session, reset_run_artifacts
from scripts.headed_agbrowse_qa_types import CommandRunner, QaCommandError, QaConfig


class HeadedAgbrowseQaTask9Test(unittest.TestCase):
    def test_deprecated_overflow_diagnostic_does_not_override_layout(self) -> None:
        self.assertEqual(layout_failures(passing_layout() | {"deprecatedDiagnostics": {"pageHorizontalOverflow": True}}), ())

    def test_layout_schema_rejects_missing_flow_and_pushed_control(self) -> None:
        layout = passing_layout()
        flow = layout["requiredFlow"]
        checks = layout["overlapClippingChecks"]
        assert isinstance(flow, dict)
        assert isinstance(flow["report"], dict)
        assert isinstance(checks, dict)
        flow["report"]["visible"] = False
        checks["pushedOffControls"] = ["button#scan"]

        failures = layout_failures(layout)

        self.assertIn("required-flow-report-hidden", failures)
        self.assertIn("pushed-off-controls", failures)

    def test_layout_requires_every_operator_stage_and_panels_in_first_viewport(self) -> None:
        layout = passing_layout()
        flow = layout["requiredFlow"]
        glance = layout["workbenchAtAGlance"]
        assert isinstance(flow, dict) and isinstance(glance, dict)
        assert isinstance(flow["candidateSuspicion"], dict)
        assert isinstance(glance["decisionPanel"], dict)
        flow["candidateSuspicion"]["inViewport"] = False
        glance["decisionPanel"]["inViewport"] = False

        failures = layout_failures(layout)

        self.assertIn("required-flow-candidate-suspicion-out-of-viewport", failures)
        self.assertIn("decision-panel-out-of-first-viewport", failures)

    def test_current_bilingual_status_contract_is_accepted(self) -> None:
        verdict = validate_claim_evidence(
            {
                "bodyText": "탐지기 출력 전문가 검토 필요. 전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다.",
                "analysisText": "탐지기 출력 전문가 검토 필요",
                "analysisToken": "detector output requires review",
                "reportText": "전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다",
                "reportToken": "report not court-ready until reviewed",
            }
        )

        self.assertTrue(verdict["candidateSignalExpertReview"])
        self.assertTrue(verdict["reportNotCourtReadyExpertReview"])
        self.assertFalse(verdict["forbiddenConfirmation"])

    def test_claim_evidence_requires_text_from_the_target_panels(self) -> None:
        verdict = validate_claim_evidence(
            {
                "bodyText": (
                    "candidate signal requires expert review. "
                    "report not court-ready until reviewed."
                ),
                "analysisText": "",
                "analysisToken": "",
                "reportText": "",
                "reportToken": "",
            }
        )

        self.assertFalse(verdict["candidateSignalExpertReview"])
        self.assertFalse(verdict["reportNotCourtReadyExpertReview"])

    def test_approved_analysis_and_report_wording_families_are_accepted(self) -> None:
        cases = (
            (
                "candidate signal requires expert review",
                "report not court-ready until reviewed",
            ),
            (
                "analysis output requires expert review",
                "report is not court-ready pending expert review",
            ),
            (
                "detector output requires review",
                "report not court-ready until reviewed",
            ),
        )
        for analysis, report in cases:
            with self.subTest(analysis=analysis, report=report):
                verdict = validate_claim_evidence(
                    {
                        "bodyText": f"{analysis}. {report}.",
                        "analysisText": analysis,
                        "analysisToken": "",
                        "reportText": report,
                        "reportToken": "",
                    }
                )
                self.assertTrue(verdict["candidateSignalExpertReview"])
                self.assertTrue(verdict["reportNotCourtReadyExpertReview"])

    def test_every_canonical_public_surface_claim_is_forbidden(self) -> None:
        for forbidden in FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES:
            with self.subTest(forbidden=forbidden):
                verdict = validate_claim_evidence(
                    {
                        "bodyText": (
                            "candidate signal requires expert review. "
                            "report not court-ready until reviewed. "
                            f"{forbidden}."
                        ),
                        "analysisText": "detector output requires review",
                        "analysisToken": "detector output requires review",
                        "reportText": "report not court-ready until reviewed",
                        "reportToken": "report not court-ready until reviewed",
                    }
                )
                self.assertTrue(verdict["forbiddenConfirmation"])
                self.assertFalse(verdict["candidateSignalExpertReview"])
                self.assertFalse(verdict["reportNotCourtReadyExpertReview"])

    def test_language_evidence_uses_real_toggle_and_result_cells(self) -> None:
        english = language_state("en", "high", "No source clue")
        korean = language_state("ko", "높음", "출처 단서 없음")

        self.assertEqual(validate_language_evidence(english, "en"), ())
        self.assertEqual(validate_language_evidence(korean, "ko"), ())
        english["resultRows"] = [
            {"riskCell": "high", "sourceCell": "No source clue"},
            {"riskCell": "높음", "sourceCell": "출처 단서 없음"},
        ]
        korean["koPressed"] = "false"

        self.assertIn("en-row-2-korean-risk-residue", validate_language_evidence(english, "en"))
        self.assertIn("ko-ko-aria-state-mismatch", validate_language_evidence(korean, "ko"))

    def test_evidence_validation_fails_closed_for_missing_corrupt_and_replaced_files(self) -> None:
        for mutation in ("missing", "corrupt", "replaced"):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                seed_evidence(root)
                target = root / "375x812" / "layout.json"
                if mutation == "missing":
                    target.unlink()
                elif mutation == "corrupt":
                    target.write_text("{", encoding="utf-8")
                else:
                    screenshot = root / "375x812" / "screenshot.png"
                    screenshot.write_bytes(screenshot.read_bytes() + b"replacement")

                verdict = validate_evidence_dir(root, ((375, 812),))

                self.assertFalse(verdict["passed"])

    def test_command_timeout_is_logged_and_raises(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = qa_config(root)
            runner = CommandRunner(config, root / "browser-home", timeout_seconds=0.01)

            with self.assertRaises(QaCommandError):
                runner.run(["python", "-c", "import time; time.sleep(1)"])

            self.assertIn("timeout", (root / "commands.log").read_text(encoding="utf-8"))

    def test_cdp_helper_has_finite_fetch_socket_and_command_timeouts(self) -> None:
        helper = (Path(__file__).resolve().parents[2] / "scripts/headed_agbrowse_viewport.mjs").read_text(encoding="utf-8")

        self.assertIn("AbortSignal.timeout", helper)
        self.assertIn("setTimeout", helper)

    def test_run_reset_truncates_current_logs_and_preserves_history(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            history = root / "historical"
            history.mkdir()
            (root / "commands.log").write_text("old command\n", encoding="utf-8")
            (history / "commands.log").write_text("baseline failed\n", encoding="utf-8")

            reset_run_artifacts(root, ((375, 812),))

            self.assertEqual((root / "commands.log").read_text(encoding="utf-8"), "")
            self.assertEqual((history / "commands.log").read_text(encoding="utf-8"), "baseline failed\n")

    def test_cleanup_fails_when_agbrowse_stop_fails(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            home = root / "deepfake-lens-t9-agbrowse-owned"
            home.mkdir()
            with patch("scripts.headed_agbrowse_qa_session.listener_pids", return_value=()), patch(
                "scripts.headed_agbrowse_qa_session.port_listens", return_value=False
            ):
                cleanup = cleanup_session(qa_config(root), FailingRunner(), None, home)

            self.assertFalse(cleanup["passed"])

    def test_candidate_validation_remains_a_separate_required_claim(self) -> None:
        layout = passing_layout()
        claims = layout["claims"]
        assert isinstance(claims, dict)
        claims["candidateUnvalidatedOrVerificationRequired"] = False

        self.assertIn(
            "claim-candidate-unvalidated-or-verification-required-missing",
            layout_failures(layout),
        )

def passing_layout() -> dict[str, object]:
    flow = {
        key: {"visible": True, "inViewport": True, "text": key}
        for key in (
            "evidenceSource",
            "mediaVideoCandidates",
            "candidateSuspicion",
            "analysis",
            "verification",
            "export",
            "report",
        )
    }
    return {
        "viewport": {"width": 375, "height": 812},
        "horizontalOverflow": False,
        "documentWidth": 375,
        "clientWidth": 375,
        "scrollWidth": 375,
        "primaryCta": {"visible": True, "inViewport": True, "text": "Scan"},
        "requiredFlowVisible": True,
        "requiredFlowInViewport": True,
        "requiredFlow": flow,
        "candidateAnalysisVerificationDistinct": True,
        "claims": {
            "candidateSignalExpertReview": True,
            "candidateUnvalidatedOrVerificationRequired": True,
            "exportDraft": True,
            "reportNotCourtReadyExpertReview": True,
        },
        "overlapClippingChecks": {
            "overlaps": [],
            "clipped": [],
            "pushedOffControls": [],
            "cjkClipping": [],
        },
        "workbenchAtAGlance": {
            "decisionPanel": {"visible": True, "inViewport": True},
            "candidatePanel": {"visible": True, "inViewport": True},
        },
    }


def language_state(language: str, risk: str, source: str) -> dict[str, object]:
    return {"lang": language, "activeLanguage": language, "enPressed": str(language == "en").lower(), "koPressed": str(language == "ko").lower(), "resultRows": [{"riskCell": risk, "sourceCell": source}]}


def qa_config(root: Path) -> QaConfig:
    return QaConfig("http://127.0.0.1", 18765, 19222, root, "ko", root, root, 60000)


def write_png(path: Path, width: int, height: int) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    scanlines = b"".join(b"\x00" + bytes(width * 4) for _ in range(height))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(scanlines))
        + chunk(b"IEND", b"")
    )


def seed_evidence(root: Path) -> None:
    viewport = root / "375x812"
    viewport.mkdir(parents=True)
    layout = passing_layout()
    payloads = {
        "viewport-emulation.json": {"width": 375, "height": 812, "deviceScaleFactor": 1},
        "scan-result.json": {"candidateCount": 1, "rows": 1},
        "language-en.json": language_state("en", "high", "No source clue"),
        "language-ko.json": language_state("ko", "높음", "출처 단서 없음"),
        "console.json": {"passed": True, "errors": [], "warnings": [], "info": [], "unclassifiedErrors": [], "counts": {"errors": 0, "warnings": 0, "info": 0}},
        "layout.json": layout,
    }
    import json
    for name, payload in payloads.items():
        (viewport / name).write_text(json.dumps(payload), encoding="utf-8")
    for name in ("resize.log", "snapshot.txt", "scan-wait.log", "snapshot-en.txt", "snapshot-ko.txt", "snapshot-interactive.txt", "console.txt"):
        (viewport / name).write_text("captured\n", encoding="utf-8")
    write_png(viewport / "screenshot.png", 375, 812)
    digest = __import__("hashlib").sha256((viewport / "screenshot.png").read_bytes()).hexdigest()
    (viewport / "screenshot-capture.json").write_text(json.dumps({"sha256": digest, "width": 375, "height": 812, "deviceScaleFactor": 1, "sourceRelativePath": "output/screenshot.png"}), encoding="utf-8")


class FailingRunner:
    def run(self, command: list[str], artifact: Path | None = None) -> str:
        raise QaCommandError("stop failed")
