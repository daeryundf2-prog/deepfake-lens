from __future__ import annotations

import unittest

from deepfake_lens.tests.claim_boundary_policy import TextSource
from deepfake_lens.tests.claim_boundary_policy import positive_claim_hits


class ClaimBoundaryAdversarialCases(unittest.TestCase):
    def assert_hit_pairs(
        self, sources: tuple[TextSource, ...], pairs: list[tuple[str, str]]
    ) -> None:
        self.assertEqual(
            [(hit.source, hit.phrase.lower()) for hit in positive_claim_hits(sources)],
            pairs,
        )

    def test_generic_allowance_words_do_not_hide_positive_forbidden_claims(
        self,
    ) -> None:
        given_sources = (
            TextSource(
                label="adversarial-evidence",
                text="Deepfake Lens is production-ready evidence for customers.",
            ),
            TextSource(
                label="adversarial-review",
                text="Deepfake Lens is legally admissible after internal review.",
            ),
            TextSource(
                label="adversarial-can-claim",
                text="The UI can claim authentic confirmed status.",
            ),
            TextSource(
                label="adversarial-colon-can-claim",
                text="The UI can claim: authentic confirmed status.",
            ),
            TextSource(
                label="adversarial-non-l4-can-claim",
                text="The report can claim: fake confirmed results.",
            ),
            TextSource(
                label="adversarial-allowed",
                text="Commercial-grade readiness is allowed.",
            ),
            TextSource(
                label="adversarial-return",
                text="The report returns fake confirmed results.",
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("adversarial-evidence", "production-ready"),
                ("adversarial-review", "legally admissible"),
                ("adversarial-can-claim", "authentic confirmed"),
                ("adversarial-colon-can-claim", "authentic confirmed"),
                ("adversarial-non-l4-can-claim", "fake confirmed"),
                ("adversarial-allowed", "commercial-grade"),
                ("adversarial-return", "fake confirmed"),
            ],
        )

    def test_broad_marker_words_do_not_hide_positive_forbidden_claims(self) -> None:
        given_sources = (
            TextSource(
                label="broad-claim-guide",
                text="Claim guide: Deepfake Lens is production-ready.",
            ),
            TextSource(
                label="broad-claim-boundary",
                text="Claim boundary: Deepfake Lens is legally admissible.",
            ),
            TextSource(
                label="broad-claim-ceiling",
                text="Claim ceiling: the report returns fake confirmed results.",
            ),
            TextSource(
                label="broad-only-when",
                text="The report is fake confirmed only when confidence is high.",
            ),
            TextSource(
                label="broad-requires",
                text="The UI is authentic confirmed and requires analyst review.",
            ),
            TextSource(
                label="broad-hidden-unless",
                text="Deepfake Lens is production-ready, hidden unless release review passes.",
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("broad-claim-guide", "production-ready"),
                ("broad-claim-boundary", "legally admissible"),
                ("broad-claim-ceiling", "fake confirmed"),
                ("broad-only-when", "fake confirmed"),
                ("broad-requires", "authentic confirmed"),
                ("broad-hidden-unless", "production-ready"),
            ],
        )

    def test_l4_can_claim_prefix_does_not_hide_positive_forbidden_claims(self) -> None:
        given_sources = (
            TextSource(
                label="bad-l4-fake", text="L4 can claim: fake confirmed results."
            ),
            TextSource(
                label="bad-l4-authentic",
                text="L4 can claim: authentic confirmed status.",
            ),
            TextSource(
                label="bad-l45-external",
                text="L4.5 can claim: external-verification-supported provenance.",
            ),
            TextSource(
                label="real-guardrail",
                text="L4 can claim: narrow operational strong suspicion for passing modality lanes.",
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("bad-l4-fake", "l4"),
                ("bad-l4-fake", "fake confirmed"),
                ("bad-l4-authentic", "l4"),
                ("bad-l4-authentic", "authentic confirmed"),
                ("bad-l45-external", "l4.5"),
                ("bad-l45-external", "external-verification-supported"),
            ],
        )

    def test_python_runtime_l4_strings_remain_positive_claims(self) -> None:
        given_sources = (
            TextSource(
                label="deepfake_lens/webapp.py",
                text='PUBLIC_COPY = "Deepfake Lens is L4."',
            ),
            TextSource(
                label="deepfake_lens/webapp.py", text='return "Deepfake Lens is L4.5."'
            ),
            TextSource(
                label="docs/runtime.md", text='PUBLIC_COPY = "Deepfake Lens is L4."'
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("deepfake_lens/webapp.py", "l4"),
                ("deepfake_lens/webapp.py", "l4.5"),
                ("docs/runtime.md", "l4"),
            ],
        )

    def test_bare_python_public_l4_strings_remain_positive_claims(self) -> None:
        given_sources = (
            TextSource(label="deepfake_lens/webapp.py", text='PUBLIC_COPY = "L4"'),
            TextSource(label="deepfake_lens/webapp.py", text='DISPLAY_BADGE = "L4.5"'),
            TextSource(label="deepfake_lens/webapp.py", text='return "L4"'),
            TextSource(label="internal-claim-level", text='claim_level = "L4"'),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("deepfake_lens/webapp.py", "l4"),
                ("deepfake_lens/webapp.py", "l4.5"),
                ("deepfake_lens/webapp.py", "l4"),
            ],
        )

    def test_same_line_guardrail_markers_do_not_hide_appended_positive_claims(
        self,
    ) -> None:
        given_sources = (
            TextSource(
                label="guardrail-phrase-appended-production",
                text="Global commercial-grade wording remains blocked. Deepfake Lens is production-ready.",
            ),
            TextSource(
                label="guardrail-phrase-appended-authentic",
                text="Commercial-grade wording is not supported. The UI is authentic confirmed.",
            ),
            TextSource(
                label="score-target-phrase-appended-fake",
                text=(
                    "`score_target_supported=true` is allowed only when the global commercial-grade contract is "
                    "also allowed. The report returns fake confirmed results."
                ),
            ),
            TextSource(
                label="global-flag-appended-production",
                text="global_commercial_grade_allowed means Deepfake Lens is production-ready.",
            ),
            TextSource(
                label="exact-line-extra-do-not",
                text=(
                    "Do not claim production-ready, court-certified, or legally admissible status, "
                    "but Deepfake Lens is production-ready."
                ),
            ),
            TextSource(
                label="exact-l4-extra-authentic",
                text="L4 can claim: narrow operational strong suspicion for passing modality lanes and authentic confirmed status.",
            ),
        )

        self.assert_hit_pairs(
            given_sources,
            [
                ("guardrail-phrase-appended-production", "production-ready"),
                ("guardrail-phrase-appended-authentic", "authentic confirmed"),
                ("score-target-phrase-appended-fake", "fake confirmed"),
                ("global-flag-appended-production", "production-ready"),
                ("exact-line-extra-do-not", "production-ready"),
                ("exact-line-extra-do-not", "court-certified"),
                ("exact-line-extra-do-not", "legally admissible"),
                ("exact-line-extra-do-not", "production-ready"),
                ("exact-l4-extra-authentic", "l4"),
                ("exact-l4-extra-authentic", "authentic confirmed"),
            ],
        )

    def test_negative_wording_marker_does_not_hide_later_positive_claim(self) -> None:
        given_source = TextSource(
            label="probe-negative-appended",
            text="Report is not-court-ready. Deepfake Lens is production-ready.",
        )

        self.assert_hit_pairs(
            (given_source,),
            [("probe-negative-appended", "production-ready")],
        )
