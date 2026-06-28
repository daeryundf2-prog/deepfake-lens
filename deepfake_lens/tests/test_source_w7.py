from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.json_types import object_list, object_value
from deepfake_lens.source_w7 import build_w7_source_attribution_gate


class SourceW7Test(unittest.TestCase):
    def test_l3_passes_only_with_known_samples_macro_f1_and_unknown_rejection(self) -> None:
        # Given: a held-out source evaluation at the W7 L3 boundary.
        payload = _source_eval(samples_per_source=50, macro_f1=0.75, unknown_samples=25, false_attribution=0.10)

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: L3 is allowed, while L4 remains blocked by stricter sample and metric requirements.
        levels = _dict(gate["levels"])
        self.assertTrue(_dict(levels["L3"])["passed"])
        self.assertFalse(_dict(levels["L4"])["passed"])
        self.assertEqual(gate["best_allowed_level"], "L3")
        self.assertTrue(gate["source_attribution_allowed"])
        self.assertTrue(gate["exact_generator_naming_allowed"])

    def test_l4_passes_only_with_two_hundred_samples_macro_f1_and_low_unknown_risk(self) -> None:
        # Given: a held-out source evaluation at the W7 L4 boundary.
        payload = _source_eval(samples_per_source=200, macro_f1=0.90, unknown_samples=80, false_attribution=0.03)

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: L4 is the best allowed source attribution level.
        levels = _dict(gate["levels"])
        self.assertTrue(_dict(levels["L4"])["passed"])
        self.assertEqual(gate["best_allowed_level"], "L4")
        self.assertTrue(gate["source_attribution_allowed"])
        self.assertTrue(gate["exact_generator_naming_allowed"])

    def test_missing_or_failed_unknown_rejection_disables_exact_generator_naming(self) -> None:
        # Given: excellent closed-set metrics but no open-set unknown rows.
        payload = _source_eval(samples_per_source=250, macro_f1=0.95, unknown_samples=0, false_attribution=0.0)

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: exact generator naming fails closed despite strong known-source metrics.
        self.assertEqual(gate["best_allowed_level"], "source_hint")
        self.assertFalse(gate["source_attribution_allowed"])
        self.assertFalse(gate["exact_generator_naming_allowed"])
        self.assertIn("w7_open_set_unknown_samples_missing", _strings(gate["blockers"]))

    def test_declared_known_source_without_heldout_rows_blocks_l3_source_attribution(self) -> None:
        # Given: known_sources declares ideogram, but held-out per_source rows only cover flux.
        payload = _source_eval(samples_per_source=50, macro_f1=0.80, unknown_samples=25, false_attribution=0.0)
        payload["known_sources"] = ["flux", "ideogram"]
        payload["per_source"] = {"flux": {"samples": 50, "top1": 50}}

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: missing held-out evidence for any declared known source fails closed.
        self.assertEqual(gate["best_allowed_level"], "source_hint")
        self.assertFalse(gate["source_attribution_allowed"])
        self.assertFalse(gate["exact_generator_naming_allowed"])
        self.assertEqual(gate["per_known_source_samples"], {"flux": 50, "ideogram": 0})
        self.assertIn("w7_l3_known_source_samples_below_50", _strings(gate["blockers"]))

    def test_open_set_labels_are_excluded_from_per_known_source_samples(self) -> None:
        # Given: per_source contains an unseen open-set label alongside declared known sources.
        payload = _source_eval(samples_per_source=50, macro_f1=0.80, unknown_samples=25, false_attribution=0.0)
        payload["known_sources"] = ["flux", "ideogram"]
        payload["per_source"] = {
            "flux": {"samples": 50, "top1": 50},
            "ideogram": {"samples": 50, "top1": 50},
            "midjourney-niji": {"samples": 75, "top1": 0},
        }

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: known-source evidence excludes open-set labels from the gate report.
        self.assertEqual(gate["best_allowed_level"], "L3")
        self.assertEqual(gate["per_known_source_samples"], {"flux": 50, "ideogram": 50})
        self.assertNotIn("midjourney-niji", _dict(gate["per_known_source_samples"]))

    def test_current_small_source_eval_remains_source_hint_with_risk_wording(self) -> None:
        # Given: current local-scale source evidence that is too small for W7 L3/L4.
        payload = _source_eval(samples_per_source=2, macro_f1=1.0, unknown_samples=1, false_attribution=0.0)

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: the report is limited to a cautious source hint with explicit false attribution risk.
        self.assertEqual(gate["best_allowed_level"], "source_hint")
        self.assertFalse(gate["exact_generator_naming_allowed"])
        self.assertIn("model-supported source hint", str(gate["wording"]))
        self.assertIn("false attribution risk", str(gate["wording"]))

    def test_claim_policy_includes_w7_blockers_when_source_attribution_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_eval_path = root / "source-eval.json"
            model_card_path = root / "model-card.json"
            _ = source_eval_path.write_text(json.dumps(_source_eval(samples_per_source=2), ensure_ascii=False), encoding="utf-8")
            _ = model_card_path.write_text(json.dumps(_ready_model_card(), ensure_ascii=False), encoding="utf-8")

            # When: claim policy reads the source-eval artifact.
            policy = build_claim_policy_report(source_eval_path=source_eval_path, model_card_path=model_card_path)

            # Then: W7 blockers prevent source attribution and exact generator claims.
            contract = _dict(policy["source_claim_contract"])
            blockers = "\n".join(_strings(contract["blockers"]))
            self.assertFalse(contract["source_attribution_allowed"])
            self.assertFalse(contract["exact_generator_claim_allowed"])
            self.assertIn("w7", blockers)
            self.assertIn("model-supported source hint", str(contract["wording"]))

    def test_malformed_w7_input_fails_closed(self) -> None:
        # Given: a malformed source-eval payload without metrics, per_source, or open_set.
        payload: dict[str, object] = {"available": True}

        # When: the W7 attribution gate is built.
        gate = build_w7_source_attribution_gate(payload)

        # Then: generator naming is disabled and missing evidence is reported.
        self.assertEqual(gate["best_allowed_level"], "source_hint")
        self.assertFalse(gate["source_attribution_allowed"])
        self.assertFalse(gate["exact_generator_naming_allowed"])
        self.assertIn("w7_macro_f1_missing", _strings(gate["blockers"]))
        self.assertIn("w7_known_source_samples_missing", _strings(gate["blockers"]))
        self.assertIn("w7_open_set_unknown_samples_missing", _strings(gate["blockers"]))


def _source_eval(
    *,
    samples_per_source: int,
    macro_f1: float = 0.80,
    unknown_samples: int = 12,
    false_attribution: float = 0.05,
) -> dict[str, object]:
    known_sources = ("flux", "ideogram")
    per_source = {source: {"samples": samples_per_source, "top1": samples_per_source} for source in known_sources}
    return {
        "available": True,
        "ready": True,
        "evaluation_scope": {"resubstitution": False},
        "samples": samples_per_source * len(known_sources) + unknown_samples,
        "known_sources": list(known_sources),
        "per_source": per_source,
        "metrics": {
            "macro_f1": macro_f1,
            "open_set_false_attribution_rate": false_attribution,
            "classified_rate": 1.0,
            "top1_accuracy": macro_f1,
        },
        "open_set": {
            "unseen_samples": unknown_samples,
            "false_attribution_rate": false_attribution,
        },
        "open_set_gate": {
            "passed": unknown_samples > 0 and false_attribution <= 0.10,
            "blockers": [] if unknown_samples > 0 else ["open_set_unseen_samples_missing"],
        },
        "heldout_claim_gate": {
            "source_attribution_allowed": True,
            "max_allowed_claim": "source_attribution",
            "blockers": [],
            "robustness_transform_report": {
                "available": True,
                "passed": True,
                "blockers": [],
            },
        },
        "source_claim_policy": {"allowed": True, "blockers": []},
    }


def _ready_model_card() -> dict[str, object]:
    return {"model": {"ready": True, "ready_blockers": []}, "claims": {"allowed": ["source_attribution"]}}


def _dict(value: object) -> dict[str, object]:
    return object_value(value)


def _strings(value: object) -> list[str]:
    return [str(item) for item in object_list(value)]


if __name__ == "__main__":
    _ = unittest.main()
