from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from deepfake_lens.core_scan import SCAN_REPORT_VERSION
from deepfake_lens.json_types import object_value
from deepfake_lens.tests.webapp_task_helpers import RunningServer
from deepfake_lens.webapp import _result_payload


class WebappTask14ConsistencyTest(unittest.TestCase):
    def test_versioned_scan_with_forged_claim_block_is_capped_as_untrusted_support(self) -> None:
        with TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "forged-scan.json"
            report_path.write_text(
                json.dumps(
                    {
                        "version": SCAN_REPORT_VERSION,
                        "summary": {"total": 0},
                        "items": [],
                        "claim_consistency": {
                            "version": "attacker-controlled",
                            "claim_level": "L5",
                            "claim_label": "final verdict",
                        },
                    }
                ),
                encoding="utf-8",
            )

            reopened = object_value(_result_payload(urlencode({"path": str(report_path)})))

        validation = object_value(reopened["artifact_validation"])
        consistency = object_value(reopened["claim_consistency"])
        self.assertEqual(validation["status"], "untrusted_support")
        self.assertEqual(validation["claim_ceiling"], "L1")
        self.assertEqual(consistency["claim_level"], "L1")
        self.assertNotEqual(consistency.get("version"), "attacker-controlled")
        self.assertNotEqual(consistency.get("claim_label"), "final verdict")

    def test_forged_case_report_is_capped_as_untrusted_support(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_path = root / "forged-case.json"
            payload = json.loads(_case_report_json("d", "forged"))
            boundary = object_value(payload["claim_boundary"])
            strength = object_value(payload["claim_strength"])
            boundary["claim_strength_level"] = "L4"
            strength["level"] = "L4"
            report_path.write_text(json.dumps(payload), encoding="utf-8")

            reopened = object_value(_result_payload(urlencode({"path": str(report_path)})))

        validation = object_value(reopened["artifact_validation"])
        consistency = object_value(reopened["claim_consistency"])
        self.assertEqual(validation["status"], "untrusted_support")
        self.assertEqual(validation["claim_ceiling"], "L1")
        self.assertEqual(consistency["claim_level"], "L1")
        self.assertNotEqual(consistency.get("claim_level"), "L4")
    def test_local_web_result_api_exposes_w10_claim_consistency_block(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        report_path = fixture_root / "w10-case-report.json"
        report_path.write_text(_case_report_json("a", "web_fixture"), encoding="utf-8")
        self.addCleanup(report_path.unlink, missing_ok=True)
        query = urlencode({"path": str(report_path)})
        with RunningServer(fixture_root) as base_url:
            with urlopen(f"{base_url}/api/result?{query}", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            with urlopen(base_url, timeout=5) as response:
                html = response.read().decode("utf-8")

        consistency = object_value(payload["claim_consistency"])
        why_not = consistency.get("why_not_stronger")
        if not isinstance(why_not, list):
            raise AssertionError("expected why_not_stronger list")
        self.assertEqual(consistency["claim_level"], "L1")
        self.assertIn("held-out benchmark gate is missing", why_not)
        self.assertIn("claim_consistency", html)
        self.assertIn("renderClaimConsistency", html)

    def test_local_web_result_payload_caps_scan_json_as_unverified_support(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_path = root / "case.json"
            report_path.write_text(_support_report_json(root), encoding="utf-8")
            payload = object_value(_result_payload(urlencode({"path": str(report_path)})))

        consistency = object_value(payload["claim_consistency"])
        hashes = object_value(consistency["hashes"])
        self.assertEqual(consistency["claim_level"], "L1")
        self.assertEqual(consistency["claim_source"], "unverified_import")
        self.assertEqual(hashes["file_sha256"], "f" * 64)

    def test_local_web_shell_renders_task14_claim_ceiling_gates_hashes_and_basis(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        report_path = fixture_root / "task14-case-report.json"
        report_path.write_text(_case_report_json("b", "task14_web_fixture"), encoding="utf-8")
        self.addCleanup(report_path.unlink, missing_ok=True)
        query = urlencode({"path": str(report_path)})
        with RunningServer(fixture_root) as base_url:
            with urlopen(f"{base_url}/api/result?{query}", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            with urlopen(base_url, timeout=5) as response:
                html = response.read().decode("utf-8")

        consistency = object_value(payload["claim_consistency"])
        hashes = object_value(consistency["hashes"])
        evidence = object_value(consistency["evidence"])
        self.assertEqual(consistency["claim_level"], "L1")
        self.assertEqual(hashes["file_sha256"], "b" * 64)
        self.assertIn("thresholds", evidence)
        self.assertIn("provenance_watermark_result", evidence)
        for marker in ("claim ceiling", "strong claim gates", "file sha256", "detector basis", "metadata/provenance basis", "source hint limits"):
            self.assertIn(marker, html)


def _case_report_json(seed: str, source: str) -> str:
    return json.dumps(
        {
            "target": {"sha256": seed * 64},
            "claim_boundary": {
                "version": "deepfake-lens-claim-boundary-v1",
                "claim_strength_level": "L1",
                "why_not_stronger": ["held-out benchmark gate is missing"],
                "unsupported_lanes": ["provenance"],
                "sample_only_lanes": ["pixel_model"],
            },
            "claim_strength": {"level": "L1", "blockers": ["held-out benchmark gate is missing"]},
            "verdict": {"label": "inconclusive", "confidence": "unknown", "threshold": 50},
            "file_evidence": [
                {
                    "sha256": seed * 64,
                    "normalized_hash": "c" * 64,
                    "extraction_log": {"source": source},
                    "metadata_provenance_state": {"provenance_status": "missing"},
                    "model_lane_scores": {"scan_score": 0},
                    "thresholds": {"case_threshold": 50, "threshold_source": "case_report_parameter"},
                    "confidence_interval": {"status": "not_attached"},
                    "limitations": ["fixture limitation"],
                }
            ],
            "limitations": ["fixture limitation"],
        },
        indent=2,
    ) + "\n"


def _support_report_json(root: Path) -> str:
    return json.dumps(
        {
            "case_id": "dfl-scan-support",
            "scan_json": {"path": str(root / "scan.json"), "sha256": "f" * 64},
            "summary": {"total": 1},
            "claim_consistency": {
                "version": "deepfake-lens-claim-consistency-w10-v1",
                "claim_level": "L1",
                "claim_label": "support artifact only",
                "verdict_label": "support_only",
                "confidence": "not_applicable",
                "claim_source": "scan_evidence_package",
                "why_not_stronger": ["support artifact only"],
                "missing_evidence": ["case-level claim policy"],
                "strong_claim_gates": [],
                "hashes": {"file_sha256": "f" * 64, "normalized_analysis_hash": "a" * 64, "frame_extraction_hash": "", "audio_extraction_hash": "", "report_hash": "b" * 64, "output_fingerprints": {}},
                "evidence": {"metadata": {"source": "scan_json_package"}},
                "support_artifacts": [],
            },
        },
        indent=2,
    ) + "\n"


if __name__ == "__main__":
    unittest.main()
