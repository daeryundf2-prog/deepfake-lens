from __future__ import annotations

import unittest
from pathlib import Path
from urllib.request import urlopen

from deepfake_lens.cli_parser import build_parser
from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server


FORBIDDEN_MARKERS = (
    "production-ready",
    "court-certified",
    "forensically proven",
    "guaranteed integrity",
    "automated court-grade verification",
    "fully verified",
    "deepfake proven",
    "fake confirmed",
    "authentic confirmed",
    "legally admissible",
)


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class WebappShellTask5Tests(unittest.TestCase):
    def test_local_web_shell_exposes_claim_honesty_review_surface(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(base_url, timeout=5) as response:
                html = response.read().decode("utf-8")

        self.assertIn('id="claim-honesty"', html)
        self.assertIn("renderClaimHonesty", html)

    def test_local_web_shell_exposes_forensic_workbench_flow_and_claim_caveats(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(base_url, timeout=5) as response:
                html = response.read().decode("utf-8")

        required_markers = (
            "Deepfake candidate review",
            "Question: is this media a deepfake candidate?",
            "why flagged",
            "Evidence source",
            "Media / video candidates",
            "Analysis status",
            "Verification status",
            "Export",
            "Report",
            "local-first",
            "candidate-unvalidated",
            "verification required",
            "analysis pending",
            "hash/check pending",
            "detector output requires review",
            "export draft",
            "report not court-ready until reviewed",
        )
        for marker in required_markers:
            self.assertIn(marker, html)
        lowered_html = html.lower()
        for marker in FORBIDDEN_MARKERS:
            self.assertNotIn(marker, lowered_html)

    def test_local_web_shell_exposes_korean_workbench_version(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(f"{base_url}/?lang=ko", timeout=5) as response:
                html = response.read().decode("utf-8")

        initial_dom = html.split("<script>", 1)[0]
        required_markers = (
            '<html lang="ko"',
            'data-default-language="en"',
            'data-active-language="ko"',
            'data-lang-option="en"',
            'data-lang-option="ko"',
            'data-i18n="workbench.title"',
            "딥페이크 후보 판별 근거",
            "Deepfake candidate review / 딥페이크 후보 판별",
            "why flagged / 의심 근거",
            "증거 소스",
            "미디어 / 비디오 후보",
            "분석 상태",
            "검증 상태",
            "내보내기",
            "보고서",
            "분석 대기",
            "내보내기 초안",
            "전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다",
            "local-first",
            "candidate-unvalidated",
            "verification required",
            "analysis pending",
            "hash/check pending",
            "detector output requires review",
            "export draft",
            "report not court-ready until reviewed",
        )
        for marker in required_markers:
            self.assertIn(marker, initial_dom)

        lowered_html = html.lower()
        for marker in FORBIDDEN_MARKERS:
            self.assertNotIn(marker, lowered_html)

        self.assertNotIn("Field evidence review workbench for local media triage and expert review.", initial_dom)

    def test_local_web_shell_localizes_dynamic_claim_panels(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(f"{base_url}/?lang=ko", timeout=5) as response:
                html = response.read().decode("utf-8")

        required_markers = (
            "claimHonesty.title",
            "claimConsistency.title",
            "claimConsistency.sourceHintFallback",
            "claim boundary / 클레임 경계",
            "claim_consistency / 클레임 일관성",
            "출처와 open-set 게이트가 통과되기 전까지 소스 귀속은 힌트로만 유지됩니다",
            "document.documentElement.dataset.activeLanguage = currentLanguage",
            "listValue(",
        )
        for marker in required_markers:
            self.assertIn(marker, html)
        self.assertNotIn("<strong>claim boundary</strong><br>claim:", html)
        self.assertNotIn("<strong>claim_consistency</strong><br>claim ceiling:", html)

    def test_local_web_shell_keeps_english_default_language(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(base_url, timeout=5) as response:
                html = response.read().decode("utf-8")

        self.assertIn('<html lang="en"', html)
        self.assertIn('data-default-language="en"', html)
        self.assertIn("Review evidence to decide whether media is a deepfake candidate, not a confirmed verdict.", html)

    def test_web_parser_exposes_local_only_allow_lan_flag(self) -> None:
        fixture_root = _fixture_root()
        parser_bundle = build_parser()

        default_args = parser_bundle.parser.parse_args(["web", "--folder", str(fixture_root)])
        lan_args = parser_bundle.parser.parse_args(["web", "--folder", str(fixture_root), "--allow-lan"])

        self.assertEqual(default_args.command, "web")
        self.assertEqual(default_args.host, "127.0.0.1")
        self.assertEqual(default_args.port, 8765)
        self.assertFalse(default_args.allow_lan)
        self.assertTrue(lan_args.allow_lan)


if __name__ == "__main__":
    unittest.main()
