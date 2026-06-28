from __future__ import annotations

import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

_PUBLIC_FORBIDDEN_CLAIMS = (
    "production-ready",
    "court-certified",
    "forensically proven",
    "guaranteed integrity",
    "automated court-grade",
    "fully verified",
    "deepfake proven",
    "fake confirmed",
    "authentic confirmed",
    "legally admissible",
    "commercial-grade",
    "strong-local",
    "external-verification-supported",
    "L4",
    "L4.5",
    "법적 확정",
    "딥페이크 확정",
    "진위 확정",
)


class DocsWave13Test(unittest.TestCase):
    def test_operator_docs_explain_claim_boundaries_and_local_network_boundary(self) -> None:
        text = _read("docs/deepfake-lens-operator-guide.md")

        for phrase in (
            "metadata-stripped media depends on pixel/model performance",
            "C2PA/SynthID are positive provenance signals only when present and verified",
            "Network boundary",
            "python -m deepfake_lens claim-policy --scan-json",
            "python -m deepfake_lens readiness --release-json",
        ):
            self.assertIn(phrase, text)

    def test_support_matrix_lists_exact_lane_statuses_and_data_requirements(self) -> None:
        text = _read("docs/deepfake-lens-support-matrix.md")

        for phrase in (
            "image sample-ready/benchmark-backed",
            "video unsupported/sample-only/benchmark-backed",
            "audio unsupported/sample-only/benchmark-backed",
            "source hint/source attribution blocked/ready",
            "provenance unavailable/present/verified",
            "independent review before stronger lane wording",
            "missing_metric_delta_evidence",
            "hidden_test_leakage",
            "unsupported_optional_verifier_treated_as_pass",
        ):
            self.assertIn(phrase, text)

    def test_benchmark_runbook_covers_public_data_modes_and_conservative_wording(self) -> None:
        text = "\n".join(
            [
                _read("docs/deepfake-lens-benchmark-reproduction-guide.md"),
                _read("docs/deepfake-lens-claim-guide.md"),
            ]
        )

        for phrase in (
            "manual-gated",
            "evaluation-only",
            "image/video/audio packs",
            "L0",
            "L1",
            "L2",
            "L3",
            "Higher internal levels are reserved",
            "Current public validation supports only local pilot review wording",
            "local, evidence-bound pilot for authorized triage only",
            "sample_only`/local triage evidence",
            "benchmark-backed evidence can claim: lane-specific suspicion with hash-backed artifacts",
            "do not use legal certainty language",
        ):
            self.assertIn(phrase, text)

    def test_docs_state_public_validation_supports_local_pilot_review_only(self) -> None:
        text = " ".join(
            "\n".join(
                [
                    _read("docs/deepfake-lens-cli.md"),
                    _read("docs/deepfake-lens-benchmark-reproduction-guide.md"),
                    _read("docs/deepfake-lens-claim-guide.md"),
                    _read("docs/deepfake-lens-operator-guide.md"),
                    _read("docs/deepfake-lens-current-execution-authority.md"),
                ]
            ).split()
        )

        for phrase in (
            "Current public validation supports local pilot review wording only",
            "bounded public image command",
            "bounded public video command",
            "bounded public audio command",
            "bounded provenance command",
            "bounded claim-policy command",
            "bounded readiness command",
            "bounded failure-loop command",
            "detector output is a candidate",
            "external use requires separate review, provenance checks, and artifact handling",
            "does not confirm that media is fake, authentic, ready for a legal conclusion, or externally verified",
            "expert review are recorded",
            "sample-only can claim: the local pipeline executed on bounded samples",
            "sample-only cannot claim: broad detector reliability or production accuracy",
            "L2 can claim: calibrated local triage for the documented artifact set",
            "L2 cannot claim: public-dataset generalization",
            "benchmark-backed local evidence can support lane-specific suspicion with",
            "benchmark-backed local evidence cannot support product-wide detection or legal",
        ):
            self.assertIn(phrase, text)

    def test_public_docs_package_metadata_avoid_forbidden_certainty_claims(self) -> None:
        text = "\n".join(
            [
                _read("README.md"),
                _read("docs/deepfake-lens-cli.md"),
                _read("docs/deepfake-lens-claim-guide.md"),
                _read("docs/deepfake-lens-quality-spec.md"),
                _read("docs/deepfake-lens-support-matrix.md"),
                _read("docs/deepfake-lens-benchmark-reproduction-guide.md"),
                _read("pyproject.toml"),
            ]
        )

        for phrase in _PUBLIC_FORBIDDEN_CLAIMS:
            self.assertNotIn(phrase, text)

    def test_package_metadata_uses_local_first_candidate_signal_wording(self) -> None:
        metadata = tomllib.loads(_read("pyproject.toml"))
        project = metadata["project"]

        self.assertEqual(
            project["description"],
            "Local-first media evidence review CLI and web app for candidate signals",
        )
        self.assertEqual(
            project["keywords"],
            [
                "deepfake-review",
                "media-evidence",
                "candidate-signal",
                "local-first",
                "benchmark",
            ],
        )

    def test_completeness_bundle_docs_match_pilot_workbench_state(self) -> None:
        text = "\n".join(
            [
                _read("README.md"),
                _read("DESIGN.md"),
                _read("docs/deepfake-lens-operator-guide.md"),
                _read("docs/deepfake-lens-quality-spec.md"),
                _read("docs/deepfake-lens-support-matrix.md"),
                _read("docs/deepfake-lens-trust-strategy.md"),
            ]
        )

        for phrase in (
            "python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser",
            "quality-gate.json",
            "web-smoke.json",
            "worktree-audit.json",
            "claim-scan.txt",
            "cleanup-receipt.txt",
            "detector output requires expert review",
            "report not court-ready until reviewed",
            "candidate-unvalidated",
            "verification required",
            "export draft",
            "detector strength did not increase",
            "analysis output",
        ):
            self.assertIn(phrase, text)


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


if __name__ == "__main__":
    _ = unittest.main()
