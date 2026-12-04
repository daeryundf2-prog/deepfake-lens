from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from deepfake_lens.json_types import int_value, object_value
from deepfake_lens.tests.webapp_task_helpers import RunningServer as running_server, post_json, schema_token


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"


class WebappEndpointTask5Tests(unittest.TestCase):
    def test_post_scan_rejects_outside_path_list_entry_with_structured_error(self) -> None:
        fixture_root = _fixture_root()
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            work = Path(tmp)
            scan_root = work / "scan-root"
            scan_root.mkdir()
            outside = work / "outside.txt"
            outside.write_text("outside file contents must not leak", encoding="utf-8")
            manifest = scan_root / "outside.paths"
            manifest.write_text(f"{outside}\n", encoding="utf-8")
            save_path = work / "scan.json"
            progress_path = work / "progress.jsonl"
            cache_path = work / "cache.json"
            hash_db_path = work / "hash-db.json"

            with running_server(fixture_root) as base_url:
                token = schema_token(base_url)
                payload = post_json(
                    base_url,
                    "/api/scan",
                    {
                        "folder": str(scan_root),
                        "path_list": str(manifest),
                        "save_path": str(save_path),
                        "progress_jsonl": str(progress_path),
                        "cache": str(cache_path),
                        "hash_db": str(hash_db_path),
                    },
                    token=token,
                )

            payload_text = json.dumps(payload, ensure_ascii=False)
            self.assertEqual(payload["error"], "path_not_allowed")
            self.assertEqual(payload["field"], "path_list")
            self.assertEqual(payload["reason"], "entry_outside_scan_root")
            self.assertIn("message", payload)
            self.assertNotIn(str(outside), payload_text)
            self.assertNotIn(str(scan_root), payload_text)
            self.assertNotIn("outside file contents must not leak", payload_text)
            self.assertNotIn("summary", payload)
            self.assertNotIn("items", payload)
            self.assertFalse(save_path.exists())
            self.assertFalse(progress_path.exists())
            self.assertFalse(cache_path.exists())
            self.assertFalse(hash_db_path.exists())

    def test_post_scan_rejects_malformed_path_list_with_structured_error(self) -> None:
        fixture_root = _fixture_root()
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            work = Path(tmp)
            scan_root = work / "scan-root"
            scan_root.mkdir()
            manifest = scan_root / "malformed.paths"
            manifest.write_text('{"not_path": "inside.txt"}\n', encoding="utf-8")
            save_path = work / "scan.json"

            with running_server(fixture_root) as base_url:
                token = schema_token(base_url)
                payload = post_json(
                    base_url,
                    "/api/scan",
                    {
                        "folder": str(scan_root),
                        "path_list": str(manifest),
                        "save_path": str(save_path),
                    },
                    token=token,
                )

            payload_text = json.dumps(payload, ensure_ascii=False)
            self.assertEqual(payload["error"], "invalid_path_list")
            self.assertEqual(payload["field"], "path_list")
            self.assertEqual(payload["reason"], "malformed_entry")
            self.assertIn("message", payload)
            self.assertNotIn(str(manifest), payload_text)
            self.assertFalse(save_path.exists())

    def test_post_scan_returns_stable_code_for_unsupported_path(self) -> None:
        fixture_root = _fixture_root()
        with running_server(fixture_root) as base_url:
            token = schema_token(base_url)
            payload = post_json(
                base_url,
                "/api/scan",
                {"folder": str(fixture_root / "missing-folder"), "max_files": 1},
                token=token,
            )

        self.assertEqual(payload["error"], "unsupported_path")
        self.assertEqual(payload["field"], "folder")
        self.assertIn("message", payload)

    def test_job_status_returns_stable_codes_for_missing_and_unknown_job_ids(self) -> None:
        with running_server(_fixture_root()) as base_url:
            token = schema_token(base_url)
            with urlopen(f"{base_url}/api/job/status", timeout=5) as response:
                missing_payload = json.loads(response.read().decode("utf-8"))
            with urlopen(f"{base_url}/api/job/status?id=unknown-http-job", timeout=5) as response:
                unknown_payload = json.loads(response.read().decode("utf-8"))
            cancel_payload = post_json(base_url, "/api/job/cancel", {"id": "unknown-cancel-http-job"}, token=token)

        self.assertEqual(missing_payload["error"], "missing_job_id")
        self.assertEqual(missing_payload["id"], "")
        self.assertEqual(missing_payload["status"], "failed")
        self.assertIn("message", missing_payload)
        self.assertEqual(unknown_payload["error"], "job_not_found")
        self.assertEqual(unknown_payload["id"], "unknown-http-job")
        self.assertEqual(unknown_payload["status"], "failed")
        self.assertIn("message", unknown_payload)
        self.assertEqual(cancel_payload["error"], "job_not_found")
        self.assertEqual(cancel_payload["id"], "unknown-cancel-http-job")
        self.assertEqual(cancel_payload["status"], "failed")

    def test_get_scan_with_save_path_is_blocked_and_does_not_write(self) -> None:
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            save_path = Path(tmp) / "blocked-get.json"
            query = urlencode({"max_files": "1", "save_path": str(save_path)})
            with running_server(_fixture_root()) as base_url:
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}/api/scan?{query}", timeout=5)

            self.assertEqual(raised.exception.code, 405)
            self.assertFalse(save_path.exists())

    def test_post_scan_requires_csrf_token(self) -> None:
        fixture_root = _fixture_root()
        with running_server(fixture_root) as base_url:
            with self.assertRaises(HTTPError) as raised:
                post_json(base_url, "/api/scan", {"folder": str(fixture_root), "max_files": 1}, token="")

        self.assertEqual(raised.exception.code, 403)
        payload = json.loads(raised.exception.read().decode("utf-8"))
        self.assertEqual(payload["error"], "csrf_required")

    def test_post_scan_rejects_absolute_save_path_outside_workspace(self) -> None:
        fixture_root = _fixture_root()
        with running_server(fixture_root) as base_url:
            token = schema_token(base_url)
            with self.assertRaises(HTTPError) as raised:
                post_json(
                    base_url,
                    "/api/scan",
                    {"folder": str(fixture_root), "max_files": 1, "save_path": "/tmp/deepfake-lens-blocked.json"},
                    token=token,
                )
            payload = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(payload["error"], "path_not_allowed")
        self.assertEqual(payload["field"], "save_path")

    def test_get_result_rejects_absolute_path_outside_workspace(self) -> None:
        query = urlencode({"path": "/tmp/deepfake-lens-outside-result.json"})
        with running_server(_fixture_root()) as base_url:
            with self.assertRaises(HTTPError) as raised:
                urlopen(f"{base_url}/api/result?{query}", timeout=5)
            payload = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(payload["error"], "path_not_allowed")
        self.assertEqual(payload["field"], "path")

    def test_get_result_rejects_request_controlled_folder_allowlist_bypass(self) -> None:
        fixture_root = _fixture_root()
        with TemporaryDirectory() as outside:
            outside_root = Path(outside)
            secret = outside_root / "secret.json"
            secret.write_text('{"leaked": true}\n', encoding="utf-8")
            query = urlencode({"path": str(secret), "folder": str(outside_root)})
            with running_server(fixture_root) as base_url:
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}/api/result?{query}", timeout=5)
                payload = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(payload["error"], "path_not_allowed")
        self.assertEqual(payload["field"], "folder")

    def test_get_result_and_download_reject_encoded_parent_traversal(self) -> None:
        traversal = "%2e%2e/%2e%2e/%2e%2e/tmp/deepfake-lens-outside-result.json"
        with running_server(_fixture_root()) as base_url:
            with self.assertRaises(HTTPError) as result_raised:
                urlopen(f"{base_url}/api/result?path={traversal}", timeout=5)
            result_payload = json.loads(result_raised.exception.read().decode("utf-8"))

            with self.assertRaises(HTTPError) as download_raised:
                urlopen(f"{base_url}/api/download?path={traversal}", timeout=5)
            download_payload = json.loads(download_raised.exception.read().decode("utf-8"))

        self.assertEqual(result_raised.exception.code, 403)
        self.assertEqual(download_raised.exception.code, 403)
        self.assertEqual(result_payload["error"], "path_not_allowed")
        self.assertEqual(download_payload["error"], "path_not_allowed")
        self.assertEqual(result_payload["field"], "path")
        self.assertEqual(download_payload["field"], "path")

    def test_download_rejects_allowed_root_source_file_export(self) -> None:
        fixture_root = _fixture_root()
        source_file = fixture_root / "README.md"
        query = urlencode({"path": str(source_file)})
        with running_server(fixture_root) as base_url:
            with self.assertRaises(HTTPError) as raised:
                urlopen(f"{base_url}/api/download?{query}", timeout=5)
            payload = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(payload["error"], "unsupported_report_path")
        self.assertEqual(payload["reason"], "unsupported_extension")
        self.assertIn("message", payload)

    def test_download_rejects_allowed_root_non_report_json_export(self) -> None:
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            non_report = Path(tmp) / "not-a-report.json"
            non_report.write_text('{"local_note": "not a Deepfake Lens report"}\n', encoding="utf-8")
            query = urlencode({"path": str(non_report)})
            with running_server(_fixture_root()) as base_url:
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}/api/download?{query}", timeout=5)
                payload = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(payload["error"], "invalid_report_artifact")
        self.assertEqual(payload["reason"], "not_deepfake_lens_report")
        self.assertIn("message", payload)

    def test_schema_marks_mutating_routes_as_post(self) -> None:
        with running_server(_fixture_root()) as base_url:
            with urlopen(f"{base_url}/api/schema", timeout=5) as response:
                schema = json.loads(response.read().decode("utf-8"))
        methods = {row["path"]: row["method"] for row in schema["endpoints"]}

        for path in ("/api/scan", "/api/compare", "/api/plan", "/api/job/start"):
            self.assertEqual(methods[path], "POST")
        self.assertEqual(schema["mutating_method"], "POST")
        self.assertEqual(
            schema["web_compute_limits"],
            {
                "concurrent_operations": 2,
                "scan_files": 5000,
                "compare_files": 500,
                "compare_models": 4,
                "workers": 8,
                "file_bytes": 2 * 1024 * 1024 * 1024,
                "per_file_timeout_seconds": 3600.0,
                "audio_analysis_seconds": 600.0,
                "checkpoint_every": 5000,
                "chunk_size": 5000,
            },
        )

    def test_post_plan_missing_chunk_dir_returns_structured_error(self) -> None:
        fixture_root = _fixture_root()
        with running_server(fixture_root) as base_url:
            token = schema_token(base_url)
            payload = post_json(
                base_url,
                "/api/plan",
                {"folder": str(fixture_root)},
                token=token,
            )

        self.assertEqual(payload["error"], "missing_chunk_dir")
        self.assertEqual(payload["field"], "chunk_dir")
        self.assertIsInstance(payload.get("message"), str)
        self.assertTrue(payload["message"])

    def test_post_scan_with_token_and_workspace_path_succeeds(self) -> None:
        fixture_root = _fixture_root()
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            save_path = Path(tmp) / "scan.json"
            with running_server(fixture_root) as base_url:
                token = schema_token(base_url)
                payload = post_json(
                    base_url,
                    "/api/scan",
                    {"folder": str(fixture_root), "max_files": 2, "pixel": "off", "save_path": str(save_path)},
                    token=token,
                )

            self.assertIn("summary", payload)
            self.assertTrue(save_path.exists())
            self.assertLessEqual(int_value(object_value(payload["summary"])["total"]), 2)


if __name__ == "__main__":
    unittest.main()
