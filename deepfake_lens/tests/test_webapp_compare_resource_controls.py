from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from unittest.mock import call
from unittest.mock import patch

from deepfake_lens.core import summarize
from deepfake_lens.core_models import BatchScanSummary
from deepfake_lens.core_models import ScanItem
from deepfake_lens.core_worker import ScanCancelledError
from deepfake_lens.json_types import JsonObject
from deepfake_lens.json_types import object_list
from deepfake_lens.json_types import object_rows
from deepfake_lens.json_types import object_value
from deepfake_lens.scan.web_payloads import _compare_payload
from deepfake_lens.tests.webapp_task_helpers import RunningServer
from deepfake_lens.tests.webapp_task_helpers import post_json
from deepfake_lens.tests.webapp_task_helpers import schema_token


ScanArgument = Path | str | int | float | bool | threading.Event | None


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class CompareResourceControlsTest(unittest.TestCase):
    def test_compare_happy_response_contract(self) -> None:
        # Given
        fixture_root = _fixture_root()

        # When
        with RunningServer(fixture_root) as base_url:
            payload = post_json(
                base_url,
                "/api/compare",
                {"max_files": 1},
                token=schema_token(base_url),
            )

        # Then
        self.assertEqual(payload["version"], "web-model-compare-v1")
        self.assertEqual(payload["folder"], str(fixture_root))
        comparisons = object_rows(payload.get("comparisons"))
        self.assertEqual(len(comparisons), 1)
        comparison = comparisons[0]
        self.assertEqual(comparison["model_path"], "local-only")
        self.assertEqual(set(comparison), {"model_path", "scores", "summary"})
        self.assertIsInstance(comparison["summary"], dict)
        self.assertIsInstance(comparison["scores"], list)

    def test_compare_preserves_singular_model_path_http_behavior(self) -> None:
        # Given
        fixture_root = _fixture_root()
        model_path = fixture_root / "model-a.json"

        # When
        with patch(
            "deepfake_lens.scan.web_payloads.scan_directory",
            return_value=(summarize([], capped=False), []),
        ):
            with RunningServer(fixture_root) as base_url:
                payload = post_json(
                    base_url,
                    "/api/compare",
                    {"max_files": 1, "model_path": str(model_path)},
                    token=schema_token(base_url),
                )

        # Then
        comparisons = object_rows(payload.get("comparisons"))
        self.assertEqual(len(comparisons), 1)
        self.assertEqual(comparisons[0]["model_path"], str(model_path))

    def test_compare_schema_drives_two_model_request(self) -> None:
        # Given
        fixture_root = _fixture_root()
        model_paths = [fixture_root / "model-a.json", fixture_root / "model-b.json"]

        # When
        with patch(
            "deepfake_lens.scan.web_payloads.scan_directory",
            return_value=(summarize([], capped=False), []),
        ) as scan_directory_mock:
            with RunningServer(fixture_root) as base_url:
                with urlopen(f"{base_url}/api/schema", timeout=5) as response:
                    schema = object_value(json.loads(response.read().decode("utf-8")))
                compare_endpoint = next(
                    endpoint
                    for endpoint in object_rows(schema.get("endpoints"))
                    if endpoint.get("path") == "/api/compare"
                )
                query_fields = [
                    field
                    for field in object_list(compare_endpoint.get("query"))
                    if isinstance(field, str)
                ]
                documented_model_field = next(
                    field for field in ("model_path", "model_paths") if field in query_fields
                )
                payload = post_json(
                    base_url,
                    "/api/compare",
                    {
                        "max_files": 1,
                        documented_model_field: [str(path) for path in model_paths],
                    },
                    token=str(schema["session_token"]),
                )

        # Then
        self.assertEqual(len(scan_directory_mock.call_args_list), 2)
        self.assertEqual(documented_model_field, "model_path")
        self.assertNotIn("model_paths", query_fields)
        self.assertEqual(set(payload), {"version", "folder", "comparisons"})
        comparisons = object_rows(payload.get("comparisons"))
        self.assertEqual([row["model_path"] for row in comparisons], [str(path) for path in model_paths])

    def test_compare_forwards_resource_controls_to_every_model_scan(self) -> None:
        # Given
        fixture_root = _fixture_root()
        model_paths = [fixture_root / "model-a.json", fixture_root / "model-b.json"]
        request_payload: JsonObject = {
            "recursive": True,
            "max_files": 7,
            "max_file_bytes": 4096,
            "per_file_timeout_seconds": 1.25,
            "audio_max_analysis_seconds": 2.5,
            "workers": 3,
            "model_path": [str(path) for path in model_paths],
        }

        # When
        with patch(
            "deepfake_lens.scan.web_payloads.scan_directory",
            return_value=(summarize([], capped=False), []),
        ) as scan_directory_mock:
            with RunningServer(fixture_root) as base_url:
                _ = post_json(
                    base_url,
                    "/api/compare",
                    request_payload,
                    token=schema_token(base_url),
                )

        # Then
        self.assertEqual(
            scan_directory_mock.call_args_list,
            [
                call(
                    fixture_root,
                    recursive=True,
                    max_files=7,
                    pixel_mode="off",
                    model_path=model_path,
                    max_file_bytes=4096,
                    per_file_timeout_seconds=1.25,
                    audio_max_analysis_seconds=2.5,
                    workers=3,
                    cancel_event=None,
                )
                for model_path in model_paths
            ],
        )

    def test_compare_rejects_invalid_resource_controls(self) -> None:
        # Given
        fixture_root = _fixture_root()
        cases = (
            ("max_file_bytes", "invalid", "malformed", 1, 2 * 1024 * 1024 * 1024),
            ("max_file_bytes", 0, "out_of_range", 1, 2 * 1024 * 1024 * 1024),
            ("max_file_bytes", 2 * 1024 * 1024 * 1024 + 1, "out_of_range", 1, 2 * 1024 * 1024 * 1024),
            ("per_file_timeout_seconds", "invalid", "malformed", 0.0, 3_600.0),
            ("per_file_timeout_seconds", "nan", "non_finite", 0.0, 3_600.0),
            ("per_file_timeout_seconds", -0.1, "out_of_range", 0.0, 3_600.0),
            ("audio_max_analysis_seconds", "invalid", "malformed", 0.1, 600.0),
            ("audio_max_analysis_seconds", "inf", "non_finite", 0.1, 600.0),
            ("audio_max_analysis_seconds", 600.1, "out_of_range", 0.1, 600.0),
            ("workers", "invalid", "malformed", 1, 8),
            ("workers", 0, "out_of_range", 1, 8),
            ("workers", 9, "out_of_range", 1, 8),
        )

        with patch(
            "deepfake_lens.scan.web_payloads.scan_directory",
            return_value=(summarize([], capped=False), []),
        ) as scan_directory_mock:
            with RunningServer(fixture_root) as base_url:
                token = schema_token(base_url)
                for field, value, reason, minimum, maximum in cases:
                    with self.subTest(field=field, value=value):
                        # When
                        with self.assertRaises(HTTPError) as raised:
                            _ = post_json(
                                base_url,
                                "/api/compare",
                                {"max_files": 1, field: value},
                                token=token,
                            )

                        # Then
                        self.assertEqual(raised.exception.code, 400)
                        error_payload = object_value(json.loads(raised.exception.read().decode("utf-8")))
                        raised.exception.close()
                        self.assertEqual(error_payload["error"], "invalid_resource_parameter")
                        self.assertEqual(error_payload["field"], field)
                        self.assertEqual(error_payload["reason"], reason)
                        self.assertEqual(error_payload["minimum"], minimum)
                        self.assertEqual(error_payload["maximum"], maximum)

        scan_directory_mock.assert_not_called()

    def test_compare_forwards_cancellation_and_stops_between_models(self) -> None:
        # Given
        fixture_root = _fixture_root()
        model_paths = (fixture_root / "model-a.json", fixture_root / "model-b.json")
        cancel_event = threading.Event()
        query = urlencode(
            [
                ("max_files", "1"),
                ("max_file_bytes", "4096"),
                ("per_file_timeout_seconds", "1.25"),
                ("audio_max_analysis_seconds", "2.5"),
                ("workers", "3"),
                ("model_path", str(model_paths[0])),
                ("model_path", str(model_paths[1])),
            ]
        )

        def cancel_after_first_scan(
            *_args: ScanArgument,
            **_kwargs: ScanArgument,
        ) -> tuple[BatchScanSummary, list[ScanItem]]:
            cancel_event.set()
            return summarize([], capped=False), []

        # When
        with patch(
            "deepfake_lens.scan.web_payloads.scan_directory",
            side_effect=cancel_after_first_scan,
        ) as scan_directory_mock:
            with self.assertRaises(ScanCancelledError):
                _ = _compare_payload(
                    query,
                    default_folder=fixture_root,
                    cancel_event=cancel_event,
                )

        # Then
        self.assertEqual(
            scan_directory_mock.call_args_list,
            [
                call(
                    fixture_root,
                    recursive=False,
                    max_files=1,
                    pixel_mode="off",
                    model_path=model_paths[0],
                    max_file_bytes=4096,
                    per_file_timeout_seconds=1.25,
                    audio_max_analysis_seconds=2.5,
                    workers=3,
                    cancel_event=cancel_event,
                )
            ],
        )


if __name__ == "__main__":
    unittest.main()
