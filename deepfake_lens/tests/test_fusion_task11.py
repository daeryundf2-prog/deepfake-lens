from __future__ import annotations

import unittest
from typing import cast

from deepfake_lens.core import ClassificationResult, EvidenceSignal, RISK_LABELS, RiskBand, SourceConfidence, SourceGuess
from deepfake_lens.fusion import DEFAULT_FUSION_PROFILE, apply_fusion_to_result
from deepfake_lens.model_adapter import ExternalModelAnalysis


class DeepfakeLensFusionTask11Test(unittest.TestCase):
    def test_fusion_policy_keeps_verified_provenance_l5_when_passive_model_is_uncertain(self) -> None:
        result = _result(
            signals=[EvidenceSignal("검증된 생성 provenance", "official verifier", 46)],
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=22,
                confidence="low",
                model="weak-passive-model",
                detail="below threshold",
                limitations=[],
            ),
            content_provenance={
                "status": "verified",
                "official_verifier_used": True,
                "synthetic_media_likely": True,
                "provenance_type": "c2pa",
            },
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        signals = _signal_rows(policy)

        self.assertEqual(policy["status"], "verified_provenance")
        self.assertEqual(policy["overall_claim_ceiling"], "L5")
        self.assertFalse(policy["review_needed"])
        self.assertIn("passive_model_uncertain", _string_rows(policy, "limitations"))
        self.assertEqual(signals[0]["claim_ceiling"], "L5")
        self.assertEqual(signals[1]["claim_ceiling"], "L2")

    def test_fusion_policy_marks_real_camera_metadata_and_high_model_score_as_review_needed(self) -> None:
        result = _result(
            signals=[EvidenceSignal("Real camera metadata", "EXIF make/model and lens fields", 0)],
            source_guess=SourceGuess(
                "real camera metadata",
                SourceConfidence.HIGH,
                ["EXIF make/model and lens fields"],
                key="real-camera",
                family="camera",
            ),
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=91,
                confidence="high",
                model="passive-detector",
                detail="high AI score",
                limitations=[],
            ),
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        signals = _signal_rows(policy)

        self.assertTrue(policy["review_needed"])
        self.assertEqual(policy["status"], "conflict")
        self.assertEqual(fused.content_class, "review_needed")
        self.assertIn("conflict_passive_model_vs_real_camera_metadata", _string_rows(policy, "conflicts"))
        self.assertIn("상충", fused.verdict)
        self.assertEqual(signals[0]["category"], "metadata")
        self.assertEqual(signals[1]["category"], "passive_model")

    def test_fusion_policy_records_unavailable_provenance_without_negative_inference(self) -> None:
        result = _result(
            signals=[],
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=71,
                confidence="medium",
                model="passive-detector",
                detail="medium AI score",
                limitations=[],
            ),
            content_provenance={
                "status": "missing",
                "report_state": "provenance_verifier_unavailable",
                "official_verifier_used": False,
                "synthetic_media_likely": False,
            },
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        provenance_signals = [row for row in _signal_rows(policy) if row.get("category") == "provenance"]

        self.assertEqual(policy["status"], "fused")
        self.assertEqual(provenance_signals[0]["value"], "provenance_verifier_unavailable")
        self.assertEqual(provenance_signals[0]["claim_ceiling"], "none")
        self.assertIn("provenance_verifier_unavailable_not_negative_proof", _string_rows(policy, "limitations"))

    def test_w9_weakest_required_modality_caps_case_verdict_strength(self) -> None:
        result = _result(
            signals=[],
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=94,
                confidence="high",
                model="passive-detector",
                detail="strong pixel/audio suspicion",
                limitations=[],
            ),
            content_provenance={"status": "missing"},
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        w9 = _mapping(policy["w9_contract"])

        self.assertEqual(w9["weakest_required_modality_gate"], "L1")
        self.assertEqual(w9["case_verdict_band"], "suspicious")
        self.assertEqual(w9["capped_claim_level"], "L1")
        self.assertIn("weakest_required_modality_gate_cap", _string_rows(policy, "limitations"))

    def test_w9_missing_optional_lanes_are_neutral_and_visible(self) -> None:
        result = _result(
            signals=[],
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=80,
                confidence="medium",
                model="passive-detector",
                detail="model suspicion",
                limitations=[],
            ),
            content_provenance={},
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        lanes = _lane_rows(policy)
        optional_missing = {row["lane"]: row for row in lanes if row.get("status") == "missing"}

        self.assertEqual(optional_missing["metadata"]["effect_on_suspicion"], "neutral")
        self.assertEqual(optional_missing["provenance"]["effect_on_suspicion"], "neutral")
        self.assertEqual(optional_missing["watermark"]["effect_on_suspicion"], "neutral")
        self.assertGreater(fused.score, 0)

    def test_w9_positive_provenance_stays_separate_and_conflicting_model_requires_review(self) -> None:
        result = _result(
            signals=[],
            model_analysis=ExternalModelAnalysis(
                available=True,
                score=93,
                confidence="high",
                model="passive-detector",
                detail="strong model evidence",
                limitations=[],
            ),
            content_provenance={
                "status": "verified",
                "report_state": "provenance_verified",
                "synthetic_media_likely": False,
            },
        )

        fused = apply_fusion_to_result(result, DEFAULT_FUSION_PROFILE)
        policy = _fusion_policy(fused)
        w9 = _mapping(policy["w9_contract"])
        lanes = {str(row["lane"]): row for row in _lane_rows(policy)}

        self.assertTrue(policy["review_needed"])
        self.assertIn("conflict_passive_model_vs_verified_non_synthetic_provenance", _string_rows(policy, "conflicts"))
        self.assertEqual(w9["case_verdict_band"], "positive provenance signal")
        self.assertEqual(lanes["provenance"]["evidence_class"], "positive_provenance_signal")
        self.assertEqual(lanes["audio"]["evidence_class"], "missing")
        self.assertNotEqual(lanes["provenance"]["lane"], lanes["audio"]["lane"])


def _result(
    *,
    signals: list[EvidenceSignal],
    source_guess: SourceGuess | None = None,
    model_analysis: ExternalModelAnalysis | None = None,
    content_provenance: dict[str, object] | None = None,
) -> ClassificationResult:
    return ClassificationResult(
        score=20,
        band=RiskBand.LOW,
        band_label=RISK_LABELS[RiskBand.LOW],
        verdict="base",
        signals=signals,
        limitations=[],
        source_guess=source_guess or SourceGuess.unknown(),
        next_checks=[],
        model_analysis=model_analysis,
        ai_score=20,
        content_class="camera_or_human_likely",
        content_provenance=content_provenance or {},
        explanation={"version": "evidence-explanation-v1"},
    )


def _fusion_policy(result: ClassificationResult) -> dict[str, object]:
    value = result.explanation.get("fusion_policy")
    if not isinstance(value, dict):
        raise AssertionError("fusion_policy must be present")
    return cast(dict[str, object], value)


def _signal_rows(policy: dict[str, object]) -> list[dict[str, object]]:
    value = policy.get("signals")
    if not isinstance(value, list):
        raise AssertionError("fusion_policy.signals must be a list")
    rows: list[dict[str, object]] = []
    for item in cast(list[object], value):
        if not isinstance(item, dict):
            raise AssertionError("fusion_policy.signals items must be objects")
        rows.append(cast(dict[str, object], item))
    return rows


def _lane_rows(policy: dict[str, object]) -> list[dict[str, object]]:
    w9 = _mapping(policy["w9_contract"])
    value = w9.get("lane_results")
    if not isinstance(value, list):
        raise AssertionError("fusion_policy.w9_contract.lane_results must be a list")
    return [_mapping(item) for item in value]


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _string_rows(policy: dict[str, object], key: str) -> list[str]:
    value = policy.get(key)
    if not isinstance(value, list):
        raise AssertionError(f"fusion_policy.{key} must be a list")
    return [str(item) for item in cast(list[object], value)]
