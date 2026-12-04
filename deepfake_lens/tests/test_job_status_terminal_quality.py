from __future__ import annotations

import json
import unittest
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server, post_json, schema_token
from deepfake_lens.webapp_jobs import _JOBS, _JOBS_LOCK, _cancel_job_payload, _job_status_payload


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class JobStatusTerminalQualityTests(unittest.TestCase):
    def setUp(self) -> None:
        with _JOBS_LOCK:
            _JOBS.clear()

    def tearDown(self) -> None:
        with _JOBS_LOCK:
            _JOBS.clear()

    def test_status_payload_returns_terminal_failure_when_job_is_unknown(self) -> None:
        # Given: no queued, running, or finished job exists for the requested id.
        query = urlencode({"id": "unknown-job"})

        # When: the status payload is requested directly.
        payload = _job_status_payload(query)

        # Then: the response is terminal so pollers can stop.
        self.assertEqual(payload["id"], "unknown-job")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "job_not_found")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)

    def test_status_payload_returns_terminal_failure_when_id_is_missing(self) -> None:
        # Given: a malformed status query without an id.
        query = ""

        # When: the status payload is requested directly.
        payload = _job_status_payload(query)

        # Then: the response is terminal and names the input error.
        self.assertEqual(payload["id"], "")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "missing_job_id")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)

    def test_cancel_payload_returns_terminal_failure_when_job_is_unknown(self) -> None:
        # Given: no job exists for the cancellation target.
        query = urlencode({"id": "missing-cancel-job"})

        # When: the cancel payload is requested directly.
        payload = _cancel_job_payload(query)

        # Then: cancellation also uses a terminal error shape.
        self.assertEqual(payload["id"], "missing-cancel-job")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "job_not_found")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)

    def test_status_payload_preserves_complete_and_failed_jobs(self) -> None:
        # Given: terminal jobs already recorded by the worker.
        with _JOBS_LOCK:
            _JOBS["complete-job"] = {"id": "complete-job", "status": "complete", "result": {"summary": {"total": 1}}}
            _JOBS["failed-job"] = {"id": "failed-job", "status": "failed", "result": {"error": "scan failed"}}

        # When: both stored job statuses are requested.
        complete_payload = _job_status_payload(urlencode({"id": "complete-job"}))
        failed_payload = _job_status_payload(urlencode({"id": "failed-job"}))

        # Then: existing complete and failed jobs keep their recorded payloads.
        self.assertEqual(complete_payload["status"], "complete")
        self.assertEqual(complete_payload["id"], "complete-job")
        self.assertEqual(failed_payload["status"], "failed")
        self.assertEqual(failed_payload["id"], "failed-job")
        self.assertEqual(failed_payload["result"], {"error": "scan failed"})

    def test_status_route_returns_terminal_failure_when_job_is_unknown(self) -> None:
        # Given: a running local server with no matching job.
        with running_server(_fixture_root()) as base_url:
            # When: the public status route is queried for an unknown id.
            with urlopen(f"{base_url}/api/job/status?id=unknown-http-job", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))

        # Then: the HTTP JSON payload is terminal.
        self.assertEqual(payload["id"], "unknown-http-job")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "job_not_found")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)

    def test_status_route_returns_terminal_failure_when_id_is_missing(self) -> None:
        # Given: a running local server and a malformed status request.
        with running_server(_fixture_root()) as base_url:
            # When: the public status route is queried without an id.
            with urlopen(f"{base_url}/api/job/status", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))

        # Then: the HTTP JSON payload is terminal.
        self.assertEqual(payload["id"], "")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "missing_job_id")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)

    def test_cancel_route_returns_terminal_failure_when_job_is_unknown(self) -> None:
        # Given: a running local server with a valid CSRF token but no matching job.
        with running_server(_fixture_root()) as base_url:
            token = schema_token(base_url)

            # When: the public cancel route is posted for an unknown id.
            payload = post_json(base_url, "/api/job/cancel", {"id": "unknown-cancel-http-job"}, token=token)

        # Then: the cancellation response is terminal for pollers and callers.
        self.assertEqual(payload["id"], "unknown-cancel-http-job")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "job_not_found")
        self.assertEqual(payload["field"], "id")
        self.assertIn("message", payload)


if __name__ == "__main__":
    unittest.main()
