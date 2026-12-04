from __future__ import annotations

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from unittest.mock import patch

from deepfake_lens.tests.webapp_task_helpers import RunningServer, post_json, schema_token


EXPECTED_MAX_CONCURRENT_COMPUTE = 2
EXPECTED_MAX_SCAN_FILES = 5_000
EXPECTED_MAX_COMPARE_FILES = 500
EXPECTED_MAX_COMPARE_MODELS = 4
EXPECTED_MAX_WORKERS = 8
EXPECTED_MAX_CHUNK_SIZE = 5_000
EXPECTED_MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
EXPECTED_MAX_TIMEOUT_SECONDS = 3_600.0
EXPECTED_MAX_AUDIO_SECONDS = 600.0


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class WebappAdmissionBoundsTests(unittest.TestCase):
    def test_mixed_compute_endpoints_reject_admission_above_server_cap(self) -> None:
        entered = threading.Barrier(EXPECTED_MAX_CONCURRENT_COMPUTE + 1)
        release = threading.Event()

        def blocked_scan(
            _query: str,
            *,
            default_folder: Path | None,
            cancel_event: threading.Event | None = None,
        ) -> dict[str, object]:
            del default_folder, cancel_event
            entered.wait(timeout=3)
            if not release.wait(timeout=3):
                raise AssertionError("scan admission test did not release")
            return {"summary": {"total": 0}, "items": []}

        def blocked_compare(
            _query: str,
            *,
            default_folder: Path | None,
        ) -> dict[str, object]:
            del default_folder
            entered.wait(timeout=3)
            if not release.wait(timeout=3):
                raise AssertionError("compare admission test did not release")
            return {"version": "web-model-compare-v1", "comparisons": []}

        with (
            RunningServer(_fixture_root()) as base_url,
            patch("deepfake_lens.webapp._scan_payload", side_effect=blocked_scan),
            patch("deepfake_lens.webapp._compare_payload", side_effect=blocked_compare),
            patch(
                "deepfake_lens.webapp_jobs._scan_payload",
                return_value={"summary": {"total": 0}, "items": []},
            ),
            ThreadPoolExecutor(max_workers=EXPECTED_MAX_CONCURRENT_COMPUTE) as pool,
        ):
            token = schema_token(base_url)
            scan = pool.submit(post_json, base_url, "/api/scan", {"max_files": 1}, token=token)
            compare = pool.submit(post_json, base_url, "/api/compare", {"max_files": 1}, token=token)
            entered.wait(timeout=3)
            try:
                with self.assertRaises(HTTPError) as raised:
                    post_json(base_url, "/api/job/start", {"max_files": 1}, token=token)
                payload = json.loads(raised.exception.read().decode("utf-8"))
                raised.exception.close()
            finally:
                release.set()
            self.assertEqual(scan.result(timeout=3)["summary"], {"total": 0})
            self.assertEqual(compare.result(timeout=3)["comparisons"], [])

        self.assertEqual(raised.exception.code, 429)
        self.assertEqual(payload["error"], "compute_capacity_exceeded")
        self.assertEqual(payload["reason"], "server_compute_budget")
        self.assertEqual(payload["maximum"], EXPECTED_MAX_CONCURRENT_COMPUTE)

    def test_compare_rejects_get_and_requires_csrf_for_post(self) -> None:
        with RunningServer(_fixture_root()) as base_url:
            with self.assertRaises(HTTPError) as get_raised:
                urlopen(f"{base_url}/api/compare?max_files=1", timeout=5)
            get_payload = json.loads(get_raised.exception.read().decode("utf-8"))
            get_raised.exception.close()
            with self.assertRaises(HTTPError) as csrf_raised:
                post_json(base_url, "/api/compare", {"max_files": 1}, token="")
            csrf_payload = json.loads(csrf_raised.exception.read().decode("utf-8"))
            csrf_raised.exception.close()

        self.assertEqual(get_raised.exception.code, 405)
        self.assertEqual(get_payload["error"], "method_not_allowed")
        self.assertEqual(get_payload["required_method"], "POST")
        self.assertEqual(csrf_raised.exception.code, 403)
        self.assertEqual(csrf_payload["error"], "csrf_required")

    def test_resource_parameters_reject_malformed_non_finite_and_out_of_range_values(self) -> None:
        cases: tuple[tuple[str, dict[str, object], str, str, int | float, int | float], ...] = (
            ("/api/scan", {"max_files": 1, "workers": "many"}, "workers", "malformed", 1, EXPECTED_MAX_WORKERS),
            (
                "/api/scan",
                {"max_files": 1, "max_file_bytes": ""},
                "max_file_bytes",
                "malformed",
                1,
                EXPECTED_MAX_FILE_BYTES,
            ),
            (
                "/api/scan",
                {"max_files": 10**100},
                "max_files",
                "out_of_range",
                1,
                EXPECTED_MAX_SCAN_FILES,
            ),
            (
                "/api/compare",
                {"max_files": -1},
                "max_files",
                "out_of_range",
                1,
                EXPECTED_MAX_COMPARE_FILES,
            ),
            (
                "/api/job/start",
                {"max_files": 1, "per_file_timeout_seconds": "nan"},
                "per_file_timeout_seconds",
                "non_finite",
                0.0,
                EXPECTED_MAX_TIMEOUT_SECONDS,
            ),
            (
                "/api/job/start",
                {"max_files": 1, "audio_max_analysis_seconds": "inf"},
                "audio_max_analysis_seconds",
                "non_finite",
                0.1,
                EXPECTED_MAX_AUDIO_SECONDS,
            ),
            (
                "/api/scan",
                {"max_files": 1, "max_file_bytes": 10**100},
                "max_file_bytes",
                "out_of_range",
                1,
                EXPECTED_MAX_FILE_BYTES,
            ),
            (
                "/api/plan",
                {"chunk_dir": str(_fixture_root() / "chunks"), "max_files": EXPECTED_MAX_SCAN_FILES + 1},
                "max_files",
                "out_of_range",
                1,
                EXPECTED_MAX_SCAN_FILES,
            ),
            (
                "/api/plan",
                {"chunk_dir": str(_fixture_root() / "chunks"), "workers": EXPECTED_MAX_WORKERS + 1},
                "workers",
                "out_of_range",
                1,
                EXPECTED_MAX_WORKERS,
            ),
            (
                "/api/plan",
                {"chunk_dir": str(_fixture_root() / "chunks"), "chunk_size": EXPECTED_MAX_CHUNK_SIZE + 1},
                "chunk_size",
                "out_of_range",
                1,
                EXPECTED_MAX_CHUNK_SIZE,
            ),
            (
                "/api/plan",
                {"chunk_dir": str(_fixture_root() / "chunks"), "per_file_timeout_seconds": "nan"},
                "per_file_timeout_seconds",
                "non_finite",
                0.0,
                EXPECTED_MAX_TIMEOUT_SECONDS,
            ),
            (
                "/api/compare",
                {"max_files": 1, "model_path": [f"model-{index}.json" for index in range(5)]},
                "model_path",
                "out_of_range",
                1,
                EXPECTED_MAX_COMPARE_MODELS,
            ),
        )
        with RunningServer(_fixture_root()) as base_url:
            token = schema_token(base_url)
            for path, request_payload, field, reason, minimum, maximum in cases:
                with self.subTest(path=path, field=field, reason=reason):
                    with self.assertRaises(HTTPError) as raised:
                        post_json(base_url, path, request_payload, token=token)
                    payload = json.loads(raised.exception.read().decode("utf-8"))
                    raised.exception.close()
                    self.assertEqual(raised.exception.code, 400)
                    self.assertEqual(payload["error"], "invalid_resource_parameter")
                    self.assertEqual(payload["field"], field)
                    self.assertEqual(payload["reason"], reason)
                    self.assertEqual(payload["minimum"], minimum)
                    self.assertEqual(payload["maximum"], maximum)
                    self.assertIn("value", payload)
                    self.assertIsInstance(payload.get("message"), str)


if __name__ == "__main__":
    unittest.main()
