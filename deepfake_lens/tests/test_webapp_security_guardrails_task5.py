from __future__ import annotations

import json
import unittest
from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import urlopen

from deepfake_lens.json_types import object_value
from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server, post_json, schema_token
from deepfake_lens.web_security import MUTATING_ENDPOINTS


def _string_values(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


@dataclass(frozen=True, slots=True)
class RawJsonRequest:
    method: str
    path: str
    body: bytes | None = None
    headers: Mapping[str, str] | None = None
    omit_length: bool = False


class WebSecurityGuardrailsTask5Tests(unittest.TestCase):
    def _error_payload(self, error: HTTPError) -> dict[str, object]:
        payload = json.loads(error.read().decode("utf-8"))
        self.assertIsInstance(payload, dict)
        return object_value(payload)

    def _assert_structured_error(self, payload: Mapping[str, object], code: str) -> None:
        self.assertEqual(payload["error"], code)
        message = payload.get("message")
        self.assertIsInstance(message, str)
        if isinstance(message, str):
            self.assertTrue(message)

    def _raw_request_json(
        self,
        base_url: str,
        request: RawJsonRequest,
    ) -> tuple[int, dict[str, object]]:
        parsed = urlparse(base_url)
        if parsed.hostname is None or parsed.port is None:
            raise AssertionError(f"invalid test server URL: {base_url}")
        conn = HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        try:
            if request.omit_length:
                conn.putrequest(request.method, request.path)
                for key, value in (request.headers or {}).items():
                    conn.putheader(key, value)
                conn.endheaders()
                if request.body:
                    conn.send(request.body)
            else:
                conn.request(request.method, request.path, body=request.body, headers=request.headers or {})
            response = conn.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            self.assertIsInstance(payload, dict)
            return response.status, object_value(payload)
        finally:
            conn.close()

    def test_validate_host_binds_to_localhost_by_default(self) -> None:
        from deepfake_lens.webapp import build_server, validate_host

        for host in ("127.0.0.1", "localhost"):
            server = build_server(host, 0, allow_lan=False)
            server.server_close()
        for host in ("::1", "0.0.0.0", "192.168.1.100"):
            with self.assertRaises(ValueError):
                validate_host(host, allow_lan=False)

    def test_validate_host_rejects_lan_even_if_legacy_flag_is_enabled(self) -> None:
        from deepfake_lens.webapp import validate_host

        for host in ("0.0.0.0", "192.168.1.100"):
            with self.assertRaisesRegex(ValueError, "local_only_required"):
                validate_host(host, allow_lan=True)

    def test_schema_rejects_dns_rebinding_host_before_disclosing_token(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            status, payload = self._raw_request_json(
                base_url,
                RawJsonRequest("GET", "/api/schema", headers={"Host": "attacker.invalid"}),
            )

        self.assertEqual(status, 403)
        self._assert_structured_error(payload, "request_host_not_allowed")
        self.assertNotIn("session_token", payload)

    def test_schema_rejects_cross_origin_request_on_valid_loopback_host(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            status, payload = self._raw_request_json(
                base_url,
                RawJsonRequest("GET", "/api/schema", headers={"Origin": "https://attacker.invalid"}),
            )

        self.assertEqual(status, 403)
        self._assert_structured_error(payload, "request_origin_not_allowed")
        self.assertNotIn("session_token", payload)

    def test_mutating_endpoints_reject_get(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            for path in sorted(MUTATING_ENDPOINTS):
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}{path}", timeout=5)
                self.assertEqual(raised.exception.code, 405)
                payload = self._error_payload(raised.exception)
                self._assert_structured_error(payload, "method_not_allowed")
                self.assertEqual(payload["method"], "GET")
                self.assertEqual(payload["required_method"], "POST")

    def test_non_mutating_endpoints_reject_post_with_structured_error(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            status, payload = self._raw_request_json(base_url, RawJsonRequest("POST", "/api/schema"))

        self.assertEqual(status, 405)
        self._assert_structured_error(payload, "method_not_allowed")
        self.assertEqual(payload["method"], "POST")
        self.assertEqual(payload["required_method"], "GET")

    def test_mutating_endpoints_require_csrf_token(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            for path in sorted(MUTATING_ENDPOINTS):
                with self.assertRaises(HTTPError) as raised:
                    post_json(base_url, path, {}, token="")
                self.assertEqual(raised.exception.code, 403)
                payload = self._error_payload(raised.exception)
                self._assert_structured_error(payload, "csrf_required")

    def test_invalid_json_body_errors_include_message_and_preserve_details(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            missing_status, missing_payload = self._raw_request_json(
                base_url,
                RawJsonRequest(
                    "POST",
                    "/api/scan",
                    headers={"Content-Type": "application/json"},
                    omit_length=True,
                ),
            )
            malformed_status, malformed_payload = self._raw_request_json(
                base_url,
                RawJsonRequest(
                    "POST",
                    "/api/scan",
                    body=b"{",
                    headers={"Content-Type": "application/json"},
                ),
            )
            object_status, object_payload = self._raw_request_json(
                base_url,
                RawJsonRequest(
                    "POST",
                    "/api/scan",
                    body=b"[]",
                    headers={"Content-Type": "application/json"},
                ),
            )

        self.assertEqual(missing_status, 400)
        self._assert_structured_error(missing_payload, "invalid_json_body")
        self.assertEqual(malformed_status, 400)
        self._assert_structured_error(malformed_payload, "invalid_json_body")
        self.assertIsInstance(malformed_payload.get("detail"), str)
        self.assertEqual(object_status, 400)
        self._assert_structured_error(object_payload, "json_body_must_be_object")

    def test_mutating_endpoints_reject_unsafe_paths_with_json_error(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            inside = tmp_root / "inside"
            inside.mkdir()
            outside = tmp_root / "outside"
            outside.mkdir()
            with running_server(inside) as base_url:
                token = schema_token(base_url)
                with self.assertRaises(HTTPError) as raised:
                    post_json(base_url, "/api/scan", {"folder": str(outside), "recursive": True}, token=token)
                self.assertEqual(raised.exception.code, 403)
                payload = self._error_payload(raised.exception)
                self._assert_structured_error(payload, "path_not_allowed")
                self.assertEqual(payload["field"], "folder")
                self.assertEqual(payload["path"], str(outside.resolve(strict=False)))
                self.assertIn(str(inside.resolve(strict=False)), _string_values(payload.get("allowed_roots")))

    def test_path_violation_detects_outside_paths(self) -> None:
        from deepfake_lens.web_security import path_violation

        with TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            inside = tmp_root / "inside"
            inside.mkdir()
            outside = tmp_root / "outside"
            outside.mkdir()

            self.assertIsNone(path_violation({"folder": str(inside)}, default_folder=inside, cwd=inside))
            violation = path_violation({"folder": str(outside)}, default_folder=inside, cwd=inside)
            self.assertIsNotNone(violation)
            if violation is None:
                raise AssertionError("expected path violation for outside folder")
            self._assert_structured_error(violation, "path_not_allowed")
            self.assertEqual(violation.get("field"), "folder")
            self.assertEqual(violation.get("path"), str(outside.resolve(strict=False)))
            self.assertIn(str(inside.resolve(strict=False)), _string_values(violation.get("allowed_roots")))


if __name__ == "__main__":
    unittest.main()
