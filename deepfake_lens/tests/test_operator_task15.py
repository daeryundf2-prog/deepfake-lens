from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import zlib
from pathlib import Path
from urllib.parse import urlencode

from deepfake_lens.cli import main as cli_main
from deepfake_lens.operator_workflow import CLI_EXIT_CODES
from deepfake_lens.webapp import _scan_payload, _schema_payload, _status_payload, validate_host


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + kind + data + checksum.to_bytes(4, "big")


def _png() -> bytes:
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    raw = b"\x00\x00\x80\xff"
    idat = _chunk(b"IDAT", zlib.compress(raw))
    return header + ihdr + idat + _chunk(b"IEND", b"")


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected rows, got {type(value).__name__}")
    return [_mapping(item) for item in value]


class OperatorTask15Test(unittest.TestCase):
    def test_cli_resume_by_hash_records_cached_skip_status_and_stable_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "case"
            case.mkdir()
            source = case / "frame.png"
            source.write_bytes(_png())
            cache = root / "scan-cache.json"
            first_out = root / "first.json"
            second_out = root / "second.json"
            invalid_manifest = root / "bad.paths"
            invalid_manifest.write_text('{"path": "frame.png"\n', encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                first_code = cli_main(["scan", str(case), "--cache", str(cache), "--json-out", str(first_out), "--format", "json"])
                second_code = cli_main(["scan", str(case), "--cache", str(cache), "--json-out", str(second_out), "--format", "json"])
                missing_code = cli_main(["scan", str(root / "missing"), "--format", "json"])
                invalid_manifest_code = cli_main(["scan", str(case), "--path-list", str(invalid_manifest), "--format", "json"])

            second_payload = _mapping(json.loads(second_out.read_text(encoding="utf-8")))
            second_summary = _mapping(second_payload["summary"])
            second_items = _rows(second_payload["items"])

            self.assertEqual(first_code, CLI_EXIT_CODES["success"])
            self.assertEqual(second_code, CLI_EXIT_CODES["success"])
            self.assertEqual(missing_code, CLI_EXIT_CODES["unsupported_input"])
            self.assertEqual(invalid_manifest_code, CLI_EXIT_CODES["invalid_manifest"])
            self.assertEqual(CLI_EXIT_CODES["missing_dependency"], 3)
            self.assertEqual(CLI_EXIT_CODES["internal_error"], 1)
            self.assertEqual(second_summary["cached"], 1)
            self.assertEqual(second_items[0]["resume_status"], "skipped_cached_hash")

    def test_web_api_schema_status_result_and_unsupported_file_stay_local_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "case"
            case.mkdir()
            unsupported = case / "sample.unsupported"
            unsupported.write_bytes(b"not a supported media fixture")
            scan_json = root / "scan.json"
            cache = root / "cache.json"
            progress = root / "progress.jsonl"

            schema = _schema_payload()
            scan = _scan_payload(
                urlencode(
                    {
                        "folder": str(case),
                        "save_path": str(scan_json),
                        "cache": str(cache),
                        "progress_jsonl": str(progress),
                        "max_files": "5",
                    }
                ),
                default_folder=None,
            )
            status = _status_payload(urlencode({"progress_jsonl": str(progress), "cache": str(cache), "scan_json": str(scan_json)}))

            endpoints = {str(row["path"]): row for row in _rows(schema["endpoints"])}
            items = _rows(scan["items"])

            with self.assertRaisesRegex(ValueError, "local_only_required"):
                validate_host("0.0.0.0", allow_lan=False)

            self.assertEqual(schema["version"], "web-api-schema-v1")
            self.assertTrue(schema["local_only"])
            self.assertEqual(
                schema["transport"],
                "HTTP bound only to IPv4 loopback hosts 127.0.0.1 or localhost; IPv6 and LAN binding are unsupported.",
            )
            self.assertNotIn("::1", str(schema["transport"]))
            self.assertIn("/api/scan", endpoints)
            self.assertIn("/api/status", endpoints)
            self.assertIn("/api/result", endpoints)
            self.assertIn("/api/schema", endpoints)
            self.assertEqual(_mapping(scan["summary"])["unsupported_or_failed"], 1)
            self.assertEqual(items[0]["status"], "unsupported")
            self.assertIn("지원 형식", str(items[0]["error"]))
            self.assertEqual(status["status"], "complete")
            self.assertTrue(str(scan.get("saved_to", "")).endswith("scan.json"))


if __name__ == "__main__":
    unittest.main()
