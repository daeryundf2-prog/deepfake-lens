from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import urlopen

from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server, post_json, schema_token
from deepfake_lens.web_security import MUTATING_ENDPOINTS


def _string_values(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


class WebSecurityGuardrailsTask5Tests(unittest.TestCase):
    def _error_payload(self, error: HTTPError) -> dict[str, object]:
        payload = json.loads(error.read().decode("utf-8"))
        self.assertIsInstance(payload, dict)
        return payload

    def test_validate_host_binds_to_localhost_by_default(self) -> None:
        from deepfake_lens.webapp import validate_host

        for host in ("127.0.0.1", "localhost"):
            validate_host(host, allow_lan=False)
        for host in ("0.0.0.0", "192.168.1.100"):
            with self.assertRaises(ValueError):
                validate_host(host, allow_lan=False)

    def test_validate_host_allows_lan_if_flag_enabled(self) -> None:
        from deepfake_lens.webapp import validate_host

        for host in ("0.0.0.0", "192.168.1.100"):
            validate_host(host, allow_lan=True)

    def test_mutating_endpoints_reject_get(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            for path in sorted(MUTATING_ENDPOINTS):
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}{path}", timeout=5)
                self.assertEqual(raised.exception.code, 405)
                payload = self._error_payload(raised.exception)
                self.assertEqual(payload["error"], "method_not_allowed")
                self.assertEqual(payload["method"], "GET")
                self.assertEqual(payload["required_method"], "POST")

    def test_mutating_endpoints_require_csrf_token(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            for path in sorted(MUTATING_ENDPOINTS):
                with self.assertRaises(HTTPError) as raised:
                    post_json(base_url, path, {}, token="")
                self.assertEqual(raised.exception.code, 403)
                payload = self._error_payload(raised.exception)
                self.assertEqual(payload["error"], "csrf_required")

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
                self.assertEqual(payload["error"], "path_not_allowed")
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
            self.assertEqual(violation["error"], "path_not_allowed")
            self.assertEqual(violation["field"], "folder")
            self.assertEqual(violation["path"], str(outside.resolve(strict=False)))
            self.assertIn(str(inside.resolve(strict=False)), _string_values(violation.get("allowed_roots")))


if __name__ == "__main__":
    unittest.main()
