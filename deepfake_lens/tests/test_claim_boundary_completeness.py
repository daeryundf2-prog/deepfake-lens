from __future__ import annotations

import re
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Final


REPO_ROOT: Final = Path(__file__).resolve().parents[2]
FORBIDDEN_CLAIM_PATTERN: Final = re.compile(
    r"\b("
    r"production-ready|court-ready|court-certified|forensically proven|guaranteed integrity|"
    r"automated court-grade verification|fully verified|deepfake proven|"
    r"fake confirmed|authentic confirmed|legally admissible|commercial-grade|"
    r"external-verification-supported|strong-local|l4\.5|l4"
    r")\b",
    re.IGNORECASE,
)
EXPLICIT_GUARDRAIL_LINES: Final = (
    "do not claim production-ready, court-certified, or legally admissible status", "do not describe this project as production-ready, commercial-grade,",
    "strong-local, external-verification-supported, l4, or l4.5 without new external", "l4 cannot claim legal certainty without separate provenance/source gates",
    "l4 cannot claim: legal certainty or exact generator attribution without separate provenance/source gates", "tests may use a fixture phrase such as authentic confirmed to prove rejection",
    "current public validation is not commercial-grade until l4 gates pass", "global commercial-grade wording requires at least two l4 modality lanes",
    "global commercial-grade wording requires at least two l4 modality lanes and no failed required public dataset gate", "l4 can claim: narrow operational strong suspicion for passing modality lanes",
    'rg -n "production-ready|court-certified|forensically proven|guaranteed integrity|automated court-grade|fully verified|deepfake proven|fake confirmed|authentic confirmed|legally admissible|commercial-grade|external-verification-supported|l4|l4\\\\.5|법적 확정|딥페이크 확정|진위 확정" readme.md extraction.md docs || true',
)
EXPLICIT_GUARDRAIL_PHRASES: Final = (
    "`l4`: reserved for independently reviewed, current, and hash-backed evidence with strong benchmark support.", "l4: say operational triage has strong suspicion only when detector gates, metric deltas, sample counts, robustness, and independent lanes pass.",
    "l3 cannot claim: global commercial-grade detection", "one l4 modality lane permits only narrow lane wording, for example `image_lane_only`.",
    "`score_target_supported=true` is allowed only when the global commercial-grade contract is also allowed.", "l3/l4 documentation is backed by sha-256-pinned eval or holdout artifacts",
    "l3 wording requires at least 100 positive and 100 negative held-out samples per modality.", "l4 requires at least 500 positive and 500 negative held-out samples per modality plus independent review.",
    "report not court-ready until reviewed", "keep l4 hidden until robustness and independent-lane gates pass.",
    "external-verification-supported release wording is blocked by the current w14 pilot-only claim boundary", "commercial-grade reliability remains blocked until required modality failures are repaired and retested.",
    "do not claim global commercial-grade readiness from one l4 lane.", "multiple l4 modality lanes still require release review before any commercial-grade wording.",
    "global commercial-grade wording remains blocked.", "commercial-grade wording is not supported.", "l3/l4 claim strength requires eval or holdout artifact sha-256 evidence",
)
TEST_FIXTURE_PATH_PARTS: Final = ("/tests/",)
L4_CODE_STATUS_PATTERNS: Final = tuple(re.compile(pattern) for pattern in (
    r'(?:^\s*|[={(:,\[]\s*)"l4(?:\.5)?"(?:\s*[,}:)\]]|$)',
    r'\b(?:level|status|ceiling|rank|claim|best_claim|claim_level|strength_level)\s*(?:==|!=|=)\s*"l4(?:\.5)?"',
    r'\b(?:return|case)\s+"l4(?:\.5)?"', r'\b(?:get|count)\("l4(?:\.5)?"\)', r'\b_l4(?:_|\b)|\bl4_(?:[a-z0-9_]+)|^\s*l4:\s*[a-z]',
))
INTERNAL_L4_STATUS_ASSIGNMENT: Final = re.compile(
    r'\b(?:claim_level|claim_strength_level|strength_level|claim_ceiling|best_claim)\s*(?:==|!=|=)\s*"l4(?:\.5)?"'
)
L4_POLICY_REFERENCE_WORDS: Final = (
    "allow", "block", "candidate", "ceiling", "gate", "gating", "held-out", "hidden", "lane", "metric",
    "modality", "promote", "release", "require", "review", "sample", "threshold", "without",
)
SCAN_PATHS: Final = (Path("README.md"), Path("docs/deepfake-lens-claim-guide.md"), Path("docs/deepfake-lens-quality-spec.md"), Path("deepfake_lens/webapp_index.html"), Path("deepfake_lens/webapp_index_app.js"))
RUNTIME_STRING_PATHS: Final = tuple(
    path
    for path in sorted((REPO_ROOT / "deepfake_lens").glob("*.py"))
    if path.name not in {"__init__.py", "__main__.py"}
)


@dataclass(frozen=True, slots=True)
class TextSource:
    label: str
    text: str


@dataclass(frozen=True, slots=True)
class ClaimHit:
    source: str
    line_number: int
    phrase: str
    line: str

    def format(self) -> str:
        return f"{self.source}:{self.line_number}: {self.phrase}: {self.line}"


def positive_claim_hits(sources: tuple[TextSource, ...]) -> list[ClaimHit]:
    hits: list[ClaimHit] = []
    for source in sources:
        source_is_fixture = any(part in source.label for part in TEST_FIXTURE_PATH_PARTS)
        for line_number, line in enumerate(source.text.splitlines(), start=1):
            for match in FORBIDDEN_CLAIM_PATTERN.finditer(line):
                lowered = line.lower()
                if (
                    source_is_fixture
                    or _is_l4_code_reference(match.group(1), lowered, source.label)
                    or _is_explicit_guardrail(match, lowered)
                ):
                    continue
                hits.append(ClaimHit(source=source.label, line_number=line_number, phrase=match.group(1), line=line.strip()))
    return hits


def _is_l4_code_reference(phrase: str, line: str, source: str) -> bool:
    return (
        phrase.lower() in {"l4", "l4.5"}
        and (source.endswith(".py") or INTERNAL_L4_STATUS_ASSIGNMENT.search(line) is not None)
        and not _is_l4_runtime_copy_claim(line, source)
        and (
            any(pattern.search(line) for pattern in L4_CODE_STATUS_PATTERNS)
            or (
                "l4" in line
                and any(word in line for word in L4_POLICY_REFERENCE_WORDS)
            )
        )
    )


def _is_l4_runtime_copy_claim(line: str, source: str) -> bool:
    if "deepfake lens is l4" in line or "deepfake lens is l4.5" in line:
        return True
    if source.endswith("/webapp.py") and re.search(r'\b(?:return|public_copy|display_badge)\b.*"l4(?:\.5)?"', line):
        return True
    return re.search(r'\b(?:public_copy|display_badge)\b\s*=\s*"l4(?:\.5)?"', line) is not None


def _is_explicit_guardrail(_match: re.Match[str], line: str) -> bool:
    return (
        _is_explicit_guardrail_line(line)
        or _match_is_inside_explicit_guardrail_phrase(_match, line)
        or _match_is_inside_global_commercial_grade_status(_match, line)
    )


def _match_is_inside_global_commercial_grade_status(match: re.Match[str], line: str) -> bool:
    phrase = "global commercial-grade allowed"
    start = line.find(phrase)
    return start != -1 and start <= match.start() and match.end() <= start + len(phrase)


def _match_is_inside_explicit_guardrail_phrase(match: re.Match[str], line: str) -> bool:
    for phrase in EXPLICIT_GUARDRAIL_PHRASES:
        start = line.find(phrase)
        while start != -1:
            end = start + len(phrase)
            if start <= match.start() and match.end() <= end:
                return True
            start = line.find(phrase, start + 1)
    return False


def _is_explicit_guardrail_line(line: str) -> bool:
    normalized = line.strip().removeprefix("-").strip().removesuffix(".")
    return normalized in EXPLICIT_GUARDRAIL_LINES


def repository_claim_sources() -> tuple[TextSource, ...]:
    relative_paths = SCAN_PATHS + tuple(path.relative_to(REPO_ROOT) for path in RUNTIME_STRING_PATHS)
    return tuple(
        TextSource(
            label=path.as_posix(),
            text=(REPO_ROOT / path).read_text(encoding="utf-8"),
        )
        for path in relative_paths
    )


class TestClaimBoundaryCompleteness(unittest.TestCase):
    def assert_hit_pairs(self, sources: tuple[TextSource, ...], pairs: list[tuple[str, str]]) -> None:
        self.assertEqual([(hit.source, hit.phrase.lower()) for hit in positive_claim_hits(sources)], pairs)

    def test_seeded_positive_claim_fixture_is_rejected(self) -> None:
        given_source = TextSource(
            label="seeded-fixture",
            text="Deepfake Lens is production-ready and deepfake proven.",
        )

        when_hits = positive_claim_hits((given_source,))

        self.assertEqual([hit.phrase.lower() for hit in when_hits], ["production-ready", "deepfake proven"])

    def test_guardrail_contexts_remain_allowed(self) -> None:
        given_source = TextSource(
            label="guardrail",
            text="\n".join((
                "Do not claim production-ready, court-certified, or legally admissible status.",
                "L4 cannot claim legal certainty without separate provenance/source gates.",
                "Tests may use a fixture phrase such as authentic confirmed to prove rejection.",
                "Current public validation is not commercial-grade until L4 gates pass.",
                "Global commercial-grade wording requires at least two L4 modality lanes.",
                "L4 can claim: narrow operational strong suspicion for passing modality lanes.",
            )),
        )

        when_hits = positive_claim_hits((given_source,))

        self.assertEqual(when_hits, [])

    def test_generic_allowance_words_do_not_hide_positive_forbidden_claims(self) -> None:
        given_sources = (
            TextSource(label="adversarial-evidence", text="Deepfake Lens is production-ready evidence for customers."),
            TextSource(label="adversarial-review", text="Deepfake Lens is legally admissible after internal review."),
            TextSource(label="adversarial-can-claim", text="The UI can claim authentic confirmed status."),
            TextSource(label="adversarial-colon-can-claim", text="The UI can claim: authentic confirmed status."),
            TextSource(label="adversarial-non-l4-can-claim", text="The report can claim: fake confirmed results."),
            TextSource(label="adversarial-allowed", text="Commercial-grade readiness is allowed."),
            TextSource(label="adversarial-return", text="The report returns fake confirmed results."),
        )

        self.assert_hit_pairs(
            given_sources,
            [("adversarial-evidence", "production-ready"), ("adversarial-review", "legally admissible"), ("adversarial-can-claim", "authentic confirmed"), ("adversarial-colon-can-claim", "authentic confirmed"), ("adversarial-non-l4-can-claim", "fake confirmed"), ("adversarial-allowed", "commercial-grade"), ("adversarial-return", "fake confirmed")],
        )

    def test_broad_marker_words_do_not_hide_positive_forbidden_claims(self) -> None:
        given_sources = (
            TextSource(label="broad-claim-guide", text="Claim guide: Deepfake Lens is production-ready."),
            TextSource(label="broad-claim-boundary", text="Claim boundary: Deepfake Lens is legally admissible."),
            TextSource(label="broad-claim-ceiling", text="Claim ceiling: the report returns fake confirmed results."),
            TextSource(label="broad-only-when", text="The report is fake confirmed only when confidence is high."),
            TextSource(label="broad-requires", text="The UI is authentic confirmed and requires analyst review."),
            TextSource(label="broad-hidden-unless", text="Deepfake Lens is production-ready, hidden unless release review passes."),
        )

        self.assert_hit_pairs(
            given_sources,
            [("broad-claim-guide", "production-ready"), ("broad-claim-boundary", "legally admissible"), ("broad-claim-ceiling", "fake confirmed"), ("broad-only-when", "fake confirmed"), ("broad-requires", "authentic confirmed"), ("broad-hidden-unless", "production-ready")],
        )

    def test_l4_can_claim_prefix_does_not_hide_positive_forbidden_claims(self) -> None:
        given_sources = (
            TextSource(label="bad-l4-fake", text="L4 can claim: fake confirmed results."),
            TextSource(label="bad-l4-authentic", text="L4 can claim: authentic confirmed status."),
            TextSource(label="bad-l45-external", text="L4.5 can claim: external-verification-supported provenance."),
            TextSource(label="real-guardrail", text="L4 can claim: narrow operational strong suspicion for passing modality lanes."),
        )

        self.assert_hit_pairs(
            given_sources,
            [("bad-l4-fake", "l4"), ("bad-l4-fake", "fake confirmed"), ("bad-l4-authentic", "l4"), ("bad-l4-authentic", "authentic confirmed"), ("bad-l45-external", "l4.5"), ("bad-l45-external", "external-verification-supported")],
        )

    def test_python_runtime_l4_strings_remain_positive_claims(self) -> None:
        given_sources = (
            TextSource(label="deepfake_lens/webapp.py", text='PUBLIC_COPY = "Deepfake Lens is L4."'),
            TextSource(label="deepfake_lens/webapp.py", text='return "Deepfake Lens is L4.5."'),
            TextSource(label="docs/runtime.md", text='PUBLIC_COPY = "Deepfake Lens is L4."'),
        )

        self.assert_hit_pairs(given_sources, [("deepfake_lens/webapp.py", "l4"), ("deepfake_lens/webapp.py", "l4.5"), ("docs/runtime.md", "l4")])

    def test_bare_python_public_l4_strings_remain_positive_claims(self) -> None:
        given_sources = (
            TextSource(label="deepfake_lens/webapp.py", text='PUBLIC_COPY = "L4"'),
            TextSource(label="deepfake_lens/webapp.py", text='DISPLAY_BADGE = "L4.5"'),
            TextSource(label="deepfake_lens/webapp.py", text='return "L4"'),
            TextSource(label="internal-claim-level", text='claim_level = "L4"'),
        )

        self.assert_hit_pairs(
            given_sources,
            [("deepfake_lens/webapp.py", "l4"), ("deepfake_lens/webapp.py", "l4.5"), ("deepfake_lens/webapp.py", "l4")],
        )

    def test_same_line_guardrail_markers_do_not_hide_appended_positive_claims(self) -> None:
        given_sources = (
            TextSource(label="guardrail-phrase-appended-production", text="Global commercial-grade wording remains blocked. Deepfake Lens is production-ready."),
            TextSource(label="guardrail-phrase-appended-authentic", text="Commercial-grade wording is not supported. The UI is authentic confirmed."),
            TextSource(
                label="score-target-phrase-appended-fake",
                text=(
                    "`score_target_supported=true` is allowed only when the global commercial-grade contract is "
                    "also allowed. The report returns fake confirmed results."
                ),
            ),
            TextSource(label="global-flag-appended-production", text="global_commercial_grade_allowed means Deepfake Lens is production-ready."),
            TextSource(
                label="exact-line-extra-do-not",
                text=(
                    "Do not claim production-ready, court-certified, or legally admissible status, "
                    "but Deepfake Lens is production-ready."
                ),
            ),
            TextSource(label="exact-l4-extra-authentic", text="L4 can claim: narrow operational strong suspicion for passing modality lanes and authentic confirmed status."),
        )

        self.assert_hit_pairs(
            given_sources,
            [("guardrail-phrase-appended-production", "production-ready"), ("guardrail-phrase-appended-authentic", "authentic confirmed"), ("score-target-phrase-appended-fake", "fake confirmed"), ("global-flag-appended-production", "production-ready"), ("exact-line-extra-do-not", "production-ready"), ("exact-line-extra-do-not", "court-certified"), ("exact-line-extra-do-not", "legally admissible"), ("exact-line-extra-do-not", "production-ready"), ("exact-l4-extra-authentic", "l4"), ("exact-l4-extra-authentic", "authentic confirmed")],
        )

    def test_repository_sources_have_no_forbidden_positive_claims(self) -> None:
        when_hits = positive_claim_hits(repository_claim_sources())

        self.assertEqual([hit.format() for hit in when_hits], [])


if __name__ == "__main__":
    unittest.main()
