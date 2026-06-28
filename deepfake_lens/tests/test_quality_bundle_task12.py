from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.deepfake_completeness_bundle import BundlePaths, build_bundle_regression_summary
from scripts.web_smoke import browser_evidence_status, browser_width_status, run_smoke

MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


def _write_browser_artifact_set(browser_dir: Path, width: int, prefix: str, layout: dict[str, object]) -> None:
    browser_dir.mkdir(parents=True, exist_ok=True)
    if prefix == "final":
        layout_path = browser_dir / f"final-{width}-layout.json"
        console_path = browser_dir / f"final-{width}-console.txt"
        snapshot_path = browser_dir / f"final-{width}-snapshot.txt"
        screenshot_path = browser_dir / f"final-{width}.png"
    elif prefix == "remediation":
        layout_path = browser_dir / f"remediation-layout-{width}.json"
        console_path = browser_dir / f"remediation-console-{width}.txt"
        snapshot_path = browser_dir / f"remediation-snapshot-{width}.txt"
        screenshot_path = browser_dir / f"remediation-screenshot-{width}.png"
    else:
        layout_path = browser_dir / f"layout-{width}.json"
        console_path = browser_dir / f"console-{width}.txt"
        snapshot_path = browser_dir / f"snapshot-{width}.txt"
        screenshot_path = browser_dir / f"screenshot-{width}.png"
    layout_path.write_text(json.dumps(layout), encoding="utf-8")
    console_path.write_text("(no console output captured)\n", encoding="utf-8")
    snapshot_path.write_text("snapshot\n", encoding="utf-8")
    screenshot_path.write_bytes(MINIMAL_PNG)


def _valid_layout() -> dict[str, object]:
    return {
        "ok": True,
        "horizontalOverflow": False,
        "requiredFlowVisible": True,
        "primaryCta": {"visible": True, "disabled": False},
        "forbiddenVisible": [],
    }


class QualityBundleTask12Tests(unittest.TestCase):
    def test_web_smoke_reports_new_regression_checks_as_machine_readable_booleans(self) -> None:
        payload = run_smoke(_fixture_root())
        regression_checks = payload["regression_checks"]

        self.assertEqual(payload["version"], "web-smoke-v3")
        self.assertTrue(regression_checks["async_job_unknown_terminal"])
        self.assertTrue(regression_checks["async_job_missing_id_terminal"])
        self.assertTrue(regression_checks["path_list_rejection"])
        self.assertTrue(regression_checks["report_spoof_rejection"])
        self.assertTrue(regression_checks["browser_evidence_checked"])
        self.assertTrue(regression_checks["browser_evidence_valid"])
        self.assertTrue(payload["passed"])

    def test_bundle_summary_reads_web_smoke_and_browser_artifact_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            evidence = root / "evidence"
            out.mkdir()
            web_smoke = out / "web-smoke.json"
            web_smoke.write_text(
                json.dumps(
                    {
                        "passed": True,
                        "regression_checks": {
                            "async_job_unknown_terminal": True,
                            "async_job_missing_id_terminal": True,
                            "path_list_rejection": True,
                            "report_spoof_rejection": True,
                            "browser_evidence_checked": True,
                            "browser_evidence_valid": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            for width in (375, 768, 1280):
                _write_browser_artifact_set(evidence / "browser", width, "final", _valid_layout())

            summary = build_bundle_regression_summary(BundlePaths(folder=root / "fixtures", out=out, evidence_root=evidence))

        self.assertTrue(summary["web_smoke_passed"])
        self.assertTrue(summary["coverage"]["path_list_rejection"])
        self.assertTrue(summary["coverage"]["report_spoof_rejection"])
        self.assertTrue(summary["browser_evidence"]["present"])

    def test_browser_evidence_rejects_failing_initial_layout_and_selects_remediation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            browser_dir = Path(tmp)
            _write_browser_artifact_set(
                browser_dir,
                375,
                "initial",
                {
                    "ok": False,
                    "horizontalOverflow": False,
                    "requiredFlowVisible": True,
                    "primaryCta": None,
                    "forbiddenVisible": [],
                },
            )
            _write_browser_artifact_set(browser_dir, 375, "remediation", _valid_layout())

            status = browser_width_status(browser_dir, 375)

        self.assertTrue(status["valid"])
        self.assertIn("remediation-layout-375.json", status["artifacts"]["layout"])
        initial = next(candidate for candidate in status["candidates"] if candidate["name"] == "initial")
        self.assertFalse(initial["valid"])
        self.assertIn("layout ok field is false", initial["reasons"])
        self.assertIn("primary CTA is required for narrow width", initial["reasons"])

    def test_browser_evidence_rejects_empty_layout_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            browser_dir = Path(tmp)
            _write_browser_artifact_set(browser_dir, 375, "final", {})

            status = browser_width_status(browser_dir, 375)

        self.assertFalse(status["valid"])
        self.assertIn("final-375-layout.json", status["artifacts"]["layout"])
        self.assertFalse(status["semantic"]["required_flow_visible"])
        self.assertFalse(status["semantic"]["primary_cta_present"])

    def test_browser_evidence_rejects_fake_screenshot_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            browser_dir = Path(tmp)
            _write_browser_artifact_set(browser_dir, 375, "final", _valid_layout())
            (browser_dir / "final-375.png").write_bytes(b"png")

            status = browser_width_status(browser_dir, 375)

        self.assertFalse(status["valid"])
        self.assertFalse(status["screenshot"]["valid_png"])
        self.assertIn("screenshot PNG is missing, empty, or invalid", status["candidates"][0]["reasons"])

    def test_browser_evidence_rejects_console_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            browser_dir = Path(tmp)
            _write_browser_artifact_set(browser_dir, 375, "final", _valid_layout())
            (browser_dir / "final-375-console.txt").write_text("Unhandled exception in app\n", encoding="utf-8")

            status = browser_width_status(browser_dir, 375)

        self.assertFalse(status["valid"])
        self.assertFalse(status["console"]["valid"])
        self.assertIn("console contains error token", status["candidates"][0]["reasons"])

    def test_existing_t11_browser_evidence_prefers_remediation_and_rejects_initial(self) -> None:
        browser_dir = (
            Path(__file__).resolve().parents[2]
            / ".omo"
            / "evidence"
            / "deepfake-lens-quality-uplift-20260628"
            / "task-11-agbrowse-gui"
        )

        status = browser_evidence_status(browser_dir)

        self.assertTrue(status["valid"])
        width_375 = status["widths"]["375"]
        self.assertIn("remediation-layout-375.json", width_375["artifacts"]["layout"])
        initial = next(candidate for candidate in width_375["candidates"] if candidate["name"] == "initial")
        self.assertFalse(initial["valid"])
        self.assertIn("layout ok field is false", initial["reasons"])


if __name__ == "__main__":
    unittest.main()
