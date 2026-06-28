from __future__ import annotations

import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from deepfake_lens.large_scan import build_large_scan_plan
from deepfake_lens.operator_workflow import build_web_api_schema
from deepfake_lens.webapp import build_server


class LocalRuntimeWave13Tests(unittest.TestCase):
    def test_runtime_profiles_are_local_only_and_cover_cpu_gpu_tiers(self) -> None:
        schema = build_web_api_schema()
        profiles = _mapping(schema["runtime_profiles"])["profiles"]

        self.assertEqual({"cpu-light", "cpu-full", "gpu-optional"}, set(_mapping(profiles)))
        for profile in _mapping(profiles).values():
            row = _mapping(profile)
            self.assertTrue(row["local_only"])
            self.assertTrue(row["explicit_model_downloads_required"])
            self.assertFalse(row["automatic_weight_downloads"])
            self.assertIn("max_files", _mapping(row["scan_defaults"]))

    def test_large_scan_plan_records_safety_backpressure_and_cache_contracts(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "case"
            root.mkdir()
            (root / "one.txt").write_text("ordinary note", encoding="utf-8")

            plan = build_large_scan_plan(
                root,
                chunk_dir=Path(tmp) / "chunks",
                chunk_size=1,
                max_files=2,
                workers=2,
                checkpoint_every=1,
                max_file_bytes=1024,
                per_file_timeout_seconds=3.0,
                model_path=Path("models/pixel.profile.json"),
            )

        self.assertEqual(_mapping(plan["safety_policy"])["symlink_policy"], "skip_unless_explicit")
        self.assertEqual(_mapping(plan["backpressure"])["chunk_size"], 1)
        self.assertEqual(_mapping(plan["timeout_accounting"])["per_file_timeout_seconds"], 3.0)
        invalidation = _mapping(plan["cache_invalidation"])
        invalidation_keys = _string_list(invalidation["keys"])
        self.assertIn("file_sha256", invalidation_keys)
        self.assertIn("model_profile", invalidation_keys)
        self.assertIn("timeout_profile", invalidation_keys)

    def test_web_schema_lists_report_download_and_runtime_profiles(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with running_server(fixture_root) as base_url:
            with urlopen(f"{base_url}/api/schema", timeout=5) as response:
                schema = json.loads(response.read().decode("utf-8"))

        endpoint_paths = {str(row["path"]) for row in _list(schema["endpoints"])}
        self.assertIn("/api/download", endpoint_paths)
        self.assertIn("runtime_profiles", schema)
        self.assertTrue(_mapping(schema["runtime_profiles"])["local_only"])

    def test_web_download_allows_selected_root_report_and_blocks_outside_path(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "artifacts") as tmp:
            report_path = Path(tmp) / "scan-report.json"
            report_path.write_text('{"version": "deepfake-lens-scan-report-v1", "summary": {"total": 0}, "items": []}\n', encoding="utf-8")
            with running_server(fixture_root) as base_url:
                query = urlencode({"path": str(report_path)})
                with urlopen(f"{base_url}/api/download?{query}", timeout=5) as response:
                    body = response.read().decode("utf-8")
                    disposition = response.headers.get("Content-Disposition", "")

                blocked_query = urlencode({"path": "/tmp/deepfake-lens-outside-download.json"})
                with self.assertRaises(HTTPError) as raised:
                    urlopen(f"{base_url}/api/download?{blocked_query}", timeout=5)
                blocked = json.loads(raised.exception.read().decode("utf-8"))

        self.assertIn("attachment", disposition)
        self.assertIn("scan-report.json", disposition)
        self.assertIn('"items": []', body)
        self.assertEqual(raised.exception.code, 403)
        self.assertEqual(blocked["error"], "path_not_allowed")


class running_server:
    def __init__(self, fixture_root: Path) -> None:
        self._server: ThreadingHTTPServer = build_server("127.0.0.1", 0, default_folder=fixture_root, allow_lan=False)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> str:
        self._thread.start()
        port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}"

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._server.shutdown()
        self._thread.join(timeout=5)
        self._server.server_close()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected list, got {type(value).__name__}")
    return [dict(item) for item in value if isinstance(item, dict)]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"expected list, got {type(value).__name__}")
    return [str(item) for item in value]


if __name__ == "__main__":
    unittest.main()
