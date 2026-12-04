from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path
from typing import Final

from deepfake_lens.claim_status_contract import REQUIRED_STATUS_TOKENS
from deepfake_lens.claim_status_contract import STATUS_TOKENS
from deepfake_lens.tests.claim_boundary_policy import TextSource
from deepfake_lens.tests.claim_boundary_policy import positive_claim_hits
from deepfake_lens.tests.claim_boundary_policy import repository_claim_sources
from deepfake_lens.tests.claim_boundary_adversarial_cases import (
    ClaimBoundaryAdversarialCases,
)
from deepfake_lens.webapp_i18n import STATUS_LABELS
from deepfake_lens.webapp_index import index_html


REPO_ROOT: Final = Path(__file__).resolve().parents[2]
PLAN_REQUIRED_STATUS_TOKENS_SHA256: Final = (
    "1e27b1eeb17ac28b2e053926664a828388215e7a420b99044c989274d6c72024"
)
IMPORTED_TEST_CASES: Final = (ClaimBoundaryAdversarialCases,)


class TestClaimBoundaryCompleteness(unittest.TestCase):
    def assert_hit_pairs(
        self, sources: tuple[TextSource, ...], pairs: list[tuple[str, str]]
    ) -> None:
        self.assertEqual(
            [(hit.source, hit.phrase.lower()) for hit in positive_claim_hits(sources)],
            pairs,
        )

    def test_seeded_positive_claim_fixture_is_rejected(self) -> None:
        given_source = TextSource(
            label="seeded-fixture",
            text="Deepfake Lens is production-ready and deepfake proven.",
        )

        when_hits = positive_claim_hits((given_source,))

        self.assertEqual(
            [hit.phrase.lower() for hit in when_hits],
            ["production-ready", "deepfake proven"],
        )

    def test_guardrail_contexts_remain_allowed(self) -> None:
        given_source = TextSource(
            label="guardrail",
            text="\n".join(
                (
                    "Do not claim production-ready, court-certified, or legally admissible status.",
                    "L4 cannot claim legal certainty without separate provenance/source gates.",
                    "Tests may use a fixture phrase such as authentic confirmed to prove rejection.",
                    "Current public validation is not commercial-grade until L4 gates pass.",
                    "Global commercial-grade wording requires at least two L4 modality lanes.",
                    "L4 can claim: narrow operational strong suspicion for passing modality lanes.",
                )
            ),
        )

        when_hits = positive_claim_hits((given_source,))

        self.assertEqual(when_hits, [])

    def test_korean_negative_wording_remains_allowed_but_positive_certainty_fails(
        self,
    ) -> None:
        given_sources = (
            TextSource(
                label="korean-negative-legal",
                text="이 보고서는 로컬 triage 결과이며 법적 확정 판정이 아닙니다.",
            ),
            TextSource(
                label="korean-negative-authenticity",
                text="결과는 딥페이크 확정 또는 진위 확정 판정이 아닙니다.",
            ),
            TextSource(
                label="korean-positive-legal", text="이 보고서는 법적 확정 판정입니다."
            ),
            TextSource(
                label="korean-positive-deepfake",
                text="결과는 딥페이크 확정 상태입니다.",
            ),
            TextSource(
                label="korean-positive-authenticity",
                text="결과는 진위 확정 상태입니다.",
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("korean-positive-legal", "법적 확정"),
                ("korean-positive-deepfake", "딥페이크 확정"),
                ("korean-positive-authenticity", "진위 확정"),
            ],
        )

    def test_repository_sources_have_no_forbidden_positive_claims(self) -> None:
        when_hits = positive_claim_hits(repository_claim_sources())

        self.assertEqual([hit.format() for hit in when_hits], [])

    def test_plan_required_status_token_contract_fingerprint_is_stable(self) -> None:
        # This digest is the T4 plan acceptance anchor, not a second policy list.
        joined_tokens = "\n".join(sorted(REQUIRED_STATUS_TOKENS))

        self.assertEqual(
            hashlib.sha256(joined_tokens.encode("utf-8")).hexdigest(),
            PLAN_REQUIRED_STATUS_TOKENS_SHA256,
        )

    def test_required_status_tokens_have_html_python_js_and_i18n_parity(self) -> None:
        template = (REPO_ROOT / "deepfake_lens/webapp_index.html").read_text(
            encoding="utf-8"
        )
        runtime_js = index_html("task-token", language="en").split("<script>", 1)[1]
        html_tokens = set(re.findall(r'data-status-token="([^"]+)"', template))
        html_or_dynamic_tokens = html_tokens | {"export draft ready"}

        self.assertEqual(set(STATUS_TOKENS), html_or_dynamic_tokens)
        self.assertEqual(set(STATUS_LABELS["en"]), set(STATUS_TOKENS))
        self.assertEqual(set(STATUS_LABELS["ko"]), set(STATUS_TOKENS))

        for token in REQUIRED_STATUS_TOKENS:
            with self.subTest(token=token):
                self.assertIn(token, html_tokens)
                self.assertIn(token, runtime_js)
                self.assertEqual(STATUS_LABELS["en"][token], token)
                self.assertIn(token, STATUS_LABELS["ko"])
                self.assertNotEqual(STATUS_LABELS["ko"][token], token)


if __name__ == "__main__":
    _ = unittest.main()
