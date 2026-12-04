from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from deepfake_lens.claim_status_contract import FORBIDDEN_CLAIM_PATTERN


REPO_ROOT: Final = Path(__file__).resolve().parents[2]
EXPLICIT_GUARDRAIL_LINES: Final = (
    "do not claim production-ready, court-certified, or legally admissible status",
    "do not describe this project as production-ready, commercial-grade,",
    "strong-local, external-verification-supported, l4, or l4.5 without new external",
    "l4 cannot claim legal certainty without separate provenance/source gates",
    "l4 cannot claim: legal certainty or exact generator attribution without separate provenance/source gates",
    "tests may use a fixture phrase such as authentic confirmed to prove rejection",
    "current public validation is not commercial-grade until l4 gates pass",
    "global commercial-grade wording requires at least two l4 modality lanes",
    "global commercial-grade wording requires at least two l4 modality lanes and no failed required public dataset gate",
    "l4 can claim: narrow operational strong suspicion for passing modality lanes",
    'rg -n "production-ready|court-certified|forensically proven|guaranteed integrity|automated court-grade|fully verified|deepfake proven|fake confirmed|authentic confirmed|legally admissible|commercial-grade|external-verification-supported|l4|l4\\.5|법적 확정|딥페이크 확정|진위 확정" readme.md extraction.md docs || true',
)
EXPLICIT_GUARDRAIL_PHRASES: Final = (
    "`l4`: reserved for independently reviewed, current, and hash-backed evidence with strong benchmark support.",
    "l4: say operational triage has strong suspicion only when detector gates, metric deltas, sample counts, robustness, and independent lanes pass.",
    "l3 cannot claim: global commercial-grade detection",
    "one l4 modality lane permits only narrow lane wording, for example `image_lane_only`.",
    "`score_target_supported=true` is allowed only when the global commercial-grade contract is also allowed.",
    "l3/l4 documentation is backed by sha-256-pinned eval or holdout artifacts",
    "l3 wording requires at least 100 positive and 100 negative held-out samples per modality.",
    "l4 requires at least 500 positive and 500 negative held-out samples per modality plus independent review.",
    "report not court-ready until reviewed",
    "keep l4 hidden until robustness and independent-lane gates pass.",
    "external-verification-supported release wording is blocked by the current w14 pilot-only claim boundary",
    "commercial-grade reliability remains blocked until required modality failures are repaired and retested.",
    "do not claim global commercial-grade readiness from one l4 lane.",
    "multiple l4 modality lanes still require release review before any commercial-grade wording.",
    "global commercial-grade wording remains blocked.",
    "commercial-grade wording is not supported.",
    "l3/l4 claim strength requires eval or holdout artifact sha-256 evidence",
)
TEST_FIXTURE_PATH_PARTS: Final = ("/tests/",)
CLAIM_CONTRACT_PATH_SUFFIXES: Final = (
    "claim_status_contract.py",
    "claim_policy/status_contract.py",
)
L4_CODE_STATUS_PATTERNS: Final = tuple(
    re.compile(pattern)
    for pattern in (
        r'(?:^\s*|[={(:,\[]\s*)"l4(?:\.5)?"(?:\s*[,}:)\]]|$)',
        r'\b(?:level|status|ceiling|rank|claim|best_claim|claim_level|strength_level)\s*(?:==|!=|=)\s*"l4(?:\.5)?"',
        r'\b(?:return|case)\s+"l4(?:\.5)?"',
        r'\b(?:get|count)\("l4(?:\.5)?"\)',
        r"\b_l4(?:_|\b)|\bl4_(?:[a-z0-9_]+)|^\s*l4:\s*[a-z]",
    )
)
INTERNAL_L4_STATUS_ASSIGNMENT: Final = re.compile(
    r'\b(?:claim_level|claim_strength_level|strength_level|claim_ceiling|best_claim)\s*(?:==|!=|=)\s*"l4(?:\.5)?"'
)
L4_POLICY_REFERENCE_WORDS: Final = (
    "allow",
    "block",
    "candidate",
    "ceiling",
    "gate",
    "gating",
    "held-out",
    "hidden",
    "lane",
    "metric",
    "modality",
    "promote",
    "release",
    "require",
    "review",
    "sample",
    "threshold",
    "without",
)
SCAN_ROOTS: Final = (Path("docs"), Path("deepfake_lens"), Path("scripts"))
SCAN_FILES: Final = (Path("README.md"), Path("pyproject.toml"))
SCAN_SUFFIXES: Final = (".html", ".js", ".md", ".py", ".toml")
CLAUSE_BOUNDARY_PATTERN: Final = re.compile(r"[.!?;。！？；]")
NEGATIVE_WORDING_MARKERS: Final = (
    "not-court-ready",
    "아닙니다",
    "않습니다",
    "금지",
    "불가",
    "없습니다",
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
        source_is_fixture = any(
            part in source.label for part in TEST_FIXTURE_PATH_PARTS
        )
        source_is_contract = source.label.endswith(CLAIM_CONTRACT_PATH_SUFFIXES)
        for line_number, line in enumerate(source.text.splitlines(), start=1):
            for match in FORBIDDEN_CLAIM_PATTERN.finditer(line):
                phrase = match.group(0)
                lowered = line.lower()
                if (
                    source_is_fixture
                    or source_is_contract
                    or _is_l4_code_reference(phrase, lowered, source.label)
                    or _is_explicit_guardrail(match, lowered)
                ):
                    continue
                hits.append(
                    ClaimHit(
                        source=source.label,
                        line_number=line_number,
                        phrase=phrase,
                        line=line.strip(),
                    )
                )
    return hits


def _is_l4_code_reference(phrase: str, line: str, source: str) -> bool:
    return (
        phrase.lower() in {"l4", "l4.5"}
        and (
            source.endswith(".py")
            or INTERNAL_L4_STATUS_ASSIGNMENT.search(line) is not None
        )
        and not _is_l4_runtime_copy_claim(line, source)
        and (
            re.search(r"\b[a-z_]*l4(?:_5)?[a-z0-9_]*\b", line) is not None
            or any(pattern.search(line) for pattern in L4_CODE_STATUS_PATTERNS)
            or (
                "l4" in line and any(word in line for word in L4_POLICY_REFERENCE_WORDS)
            )
        )
    )


def _is_l4_runtime_copy_claim(line: str, source: str) -> bool:
    if "deepfake lens is l4" in line or "deepfake lens is l4.5" in line:
        return True
    if source.endswith("/webapp.py") and re.search(
        r'\b(?:return|public_copy|display_badge)\b.*"l4(?:\.5)?"', line
    ):
        return True
    return (
        re.search(r'\b(?:public_copy|display_badge)\b\s*=\s*"l4(?:\.5)?"', line)
        is not None
    )


def _is_explicit_guardrail(_match: re.Match[str], line: str) -> bool:
    return (
        _is_explicit_guardrail_line(line)
        or _match_is_inside_explicit_guardrail_phrase(_match, line)
        or _match_is_inside_global_commercial_grade_status(_match, line)
        or _match_is_inside_contract_definition(_match, line)
        or _match_is_inside_negative_wording(_match, line)
    )


def _match_is_inside_global_commercial_grade_status(
    match: re.Match[str], line: str
) -> bool:
    phrase = "global commercial-grade allowed"
    start = line.find(phrase)
    return start != -1 and start <= match.start() and match.end() <= start + len(phrase)


def _match_is_inside_contract_definition(_match: re.Match[str], line: str) -> bool:
    return (
        "forbidden_claim_phrases" in line
        or "forbidden_claim_pattern" in line
        or line.strip().startswith('r"')
    )


def _match_is_inside_negative_wording(_match: re.Match[str], line: str) -> bool:
    for marker in NEGATIVE_WORDING_MARKERS:
        marker_start = line.find(marker)
        while marker_start != -1:
            marker_end = marker_start + len(marker)
            if marker_start <= _match.start() and _match.end() <= marker_end:
                return True
            if _match.end() <= marker_start and _shares_clause(
                _match, line, marker_start
            ):
                return True
            marker_start = line.find(marker, marker_start + 1)
    return False


def _shares_clause(match: re.Match[str], line: str, marker_start: int) -> bool:
    clause_start = 0
    for boundary in CLAUSE_BOUNDARY_PATTERN.finditer(line, 0, match.start()):
        clause_start = boundary.end()
    clause_end = len(line)
    next_boundary = CLAUSE_BOUNDARY_PATTERN.search(line, match.start())
    if next_boundary is not None:
        clause_end = next_boundary.start()
    return clause_start <= match.start() and marker_start < clause_end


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
    relative_paths = sorted(
        {
            *SCAN_FILES,
            *(
                path.relative_to(REPO_ROOT)
                for root in SCAN_ROOTS
                for path in (REPO_ROOT / root).rglob("*")
                if path.is_file() and path.suffix in SCAN_SUFFIXES
            ),
        }
    )
    return tuple(
        TextSource(
            label=path.as_posix(),
            text=(REPO_ROOT / path).read_text(encoding="utf-8"),
        )
        for path in relative_paths
    )
