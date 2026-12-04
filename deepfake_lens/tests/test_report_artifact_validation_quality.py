from __future__ import annotations

import json
import unittest
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from deepfake_lens.claim_policy.status_contract import has_forbidden_public_claim
from deepfake_lens.json_types import JsonObject, object_value
from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class ReportArtifactValidationQualityTests(unittest.TestCase):
    def test_download_rejects_spoofed_summary_items_artifact_when_marker_is_missing(self) -> None:
        with _artifact_path("spoof-summary-items.json", {"summary": {"total": 0}, "items": []}) as report_path:
            payload = _download_error(report_path)

        self.assertEqual(payload["code"], 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "not_deepfake_lens_report")
        self.assertIn("message", payload)

    def test_download_rejects_spoofed_claim_consistency_artifact_when_marker_is_missing(self) -> None:
        with _artifact_path("spoof-claim-consistency.json", {"claim_consistency": {"status": "sample-only"}}) as report_path:
            payload = _download_error(report_path)

        self.assertEqual(payload["code"], 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "not_deepfake_lens_report")
        self.assertIn("message", payload)

    def test_download_rejects_versioned_report_with_unsafe_claim_content(self) -> None:
        forged = {
            "version": "deepfake-lens-scan-report-v1",
            "summary": {"total": 0},
            "items": [],
            "claim_level": "L5",
            "note": "confirmed fake",
        }
        with _artifact_path("forged-versioned-report.json", forged) as report_path:
            payload = _download_error(report_path)

        self.assertEqual(payload["code"], 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "unsafe_claim_content")

    def test_result_reopen_drops_spoofed_claim_consistency_when_marker_is_missing(self) -> None:
        payload = {"claim_consistency": {"version": "spoofed", "claim_level": "L3"}, "note": "local JSON only"}
        with _artifact_path("spoof-result-claim-consistency.json", payload) as report_path:
            reopened = _result_success(report_path)

        artifact_validation = object_value(reopened.get("artifact_validation"))
        self.assertEqual(artifact_validation["status"], "unrecognized")
        self.assertNotIn("claim_consistency", reopened)

    def test_result_reopen_strips_unrecognized_claim_surfaces_and_preserves_benign_json(self) -> None:
        payload = {
            "claim_boundary": {"claim_strength_level": "L5"},
            "claim_honesty": {"claim_level": "L4"},
            "claim_strength": {"level": "L5"},
            "claim_level": "L5",
            "claim_ceiling": "L4.5",
            "strength_level": "L4",
            "best_claim": "L5",
            "nested": {
                "claim_boundary": {"claim_strength_level": "L5"},
                "rows": [{"claim_honesty": {"best_claim": "L5"}, "benign": "preserved"}],
            },
            "benign": {"level": "L5", "note": "preserved"},
        }
        with _artifact_path("unrecognized-claim-surfaces.json", payload) as report_path:
            reopened = _result_success(report_path)

        artifact_validation = object_value(reopened.get("artifact_validation"))
        self.assertEqual(artifact_validation["status"], "unrecognized")
        self.assertEqual(reopened.get("benign"), {"level": "L5", "note": "preserved"})
        self.assertEqual(reopened.get("nested"), {"rows": [{"benign": "preserved"}]})
        for claim_key in (
            "claim_boundary",
            "claim_honesty",
            "claim_strength",
            "claim_level",
            "claim_ceiling",
            "claim_strength_level",
            "strength_level",
            "best_claim",
        ):
            self.assertNotIn(claim_key, reopened)

    def test_result_reopen_neutralizes_forbidden_arbitrary_and_nested_strings(self) -> None:
        forbidden = "confirmed fake and production-ready"
        payload = {
            "version": "deepfake-lens-scan-report-v1",
            "summary": {"total": 0},
            "items": [],
            "note": forbidden,
            "nested": {
                "unsafe": forbidden,
                "benign": "analyst observation preserved",
            },
        }
        with _artifact_path("imported-string-claims.json", payload) as report_path:
            reopened = _result_success(report_path)

        serialized = json.dumps(reopened, ensure_ascii=False)
        self.assertFalse(has_forbidden_public_claim(serialized))
        self.assertNotIn(forbidden, serialized)
        nested = object_value(reopened.get("nested"))
        self.assertEqual(nested["benign"], "analyst observation preserved")

    def test_download_rejects_non_object_json_artifact(self) -> None:
        with _raw_artifact_path("non-object.json", "[]\n") as report_path:
            payload = _download_error(report_path)

        self.assertEqual(payload["code"], 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "non_object_json")
        self.assertIn("message", payload)

    def test_download_rejects_malformed_json_artifact(self) -> None:
        with _raw_artifact_path("malformed.json", '{"summary": ') as report_path:
            payload = _download_error(report_path)

        self.assertEqual(payload["code"], 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "malformed_json")
        self.assertIn("message", payload)

    def test_download_allows_valid_scan_artifact_with_attachment_header(self) -> None:
        payload = {"version": "deepfake-lens-scan-report-v1", "summary": {"total": 0}, "items": []}
        with _artifact_path("scan.json", payload) as report_path:
            response = _download_success(report_path)

        body = object_value(response.get("body"))
        self.assertEqual(body["version"], "deepfake-lens-scan-report-v1")
        self.assertIn("attachment", str(response["disposition"]))
        self.assertIn("scan.json", str(response["disposition"]))

    def test_download_allows_valid_merge_artifact_with_attachment_header(self) -> None:
        payload = {
            "summary": {"total": 0},
            "items": [],
            "merge": {"version": "scan-merge-v1", "source_reports": [], "source_report_count": 0},
        }
        with _artifact_path("merge.json", payload) as report_path:
            response = _download_success(report_path)

        body = object_value(response.get("body"))
        merge = object_value(body.get("merge"))
        self.assertEqual(merge["version"], "scan-merge-v1")
        self.assertIn("attachment", str(response["disposition"]))
        self.assertIn("merge.json", str(response["disposition"]))

    def test_download_allows_valid_temporal_artifact_with_attachment_header(self) -> None:
        payload = {
            "version": "temporal-consistency-report-v1",
            "claim_ceiling": "sample-only",
            "threshold": 67,
            "groups": [],
        }
        with _artifact_path("temporal.json", payload) as report_path:
            response = _download_success(report_path)

        body = object_value(response.get("body"))
        self.assertEqual(body["version"], "temporal-consistency-report-v1")
        self.assertIn("attachment", str(response["disposition"]))
        self.assertIn("temporal.json", str(response["disposition"]))

    def test_download_allows_valid_scan_status_artifact_with_attachment_header(self) -> None:
        payload = {
            "version": "scan-status-v1",
            "status": "complete",
            "processed_items": 0,
            "total_items": 0,
            "finish_summary": {"total": 0},
        }
        with _artifact_path("status.json", payload) as report_path:
            response = _download_success(report_path)

        body = object_value(response.get("body"))
        self.assertEqual(body["version"], "scan-status-v1")
        self.assertIn("attachment", str(response["disposition"]))
        self.assertIn("status.json", str(response["disposition"]))


class _artifact_path:
    def __init__(self, name: str, payload: Mapping[str, object]) -> None:
        self._name = name
        self._payload = payload
        self._tmp: TemporaryDirectory[str] | None = None

    def __enter__(self) -> Path:
        self._tmp = TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts")
        path = Path(self._tmp.name) / self._name
        path.write_text(json.dumps(self._payload, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()


class _raw_artifact_path:
    def __init__(self, name: str, text: str) -> None:
        self._name = name
        self._text = text
        self._tmp: TemporaryDirectory[str] | None = None

    def __enter__(self) -> Path:
        self._tmp = TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts")
        path = Path(self._tmp.name) / self._name
        path.write_text(self._text, encoding="utf-8")
        return path

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()


def _download_error(report_path: Path) -> dict[str, object]:
    query = urlencode({"path": str(report_path)})
    with running_server(_fixture_root()) as base_url:
        with unittest.TestCase().assertRaises(HTTPError) as raised:
            urlopen(f"{base_url}/api/download?{query}", timeout=5)
        payload: JsonObject = object_value(json.loads(raised.exception.read().decode("utf-8")))
    payload["code"] = raised.exception.code
    return payload


def _download_success(report_path: Path) -> dict[str, object]:
    query = urlencode({"path": str(report_path)})
    with running_server(_fixture_root()) as base_url:
        with urlopen(f"{base_url}/api/download?{query}", timeout=5) as response:
            return {
                "body": json.loads(response.read().decode("utf-8")),
                "disposition": response.headers.get("Content-Disposition", ""),
            }


def _result_success(report_path: Path) -> JsonObject:
    query = urlencode({"path": str(report_path)})
    with running_server(_fixture_root()) as base_url:
        with urlopen(f"{base_url}/api/result?{query}", timeout=5) as response:
            return object_value(json.loads(response.read().decode("utf-8")))


if __name__ == "__main__":
    unittest.main()
