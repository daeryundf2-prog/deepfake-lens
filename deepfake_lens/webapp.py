from __future__ import annotations

import json
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .web_security import MUTATING_ENDPOINTS, path_violation, payload_to_query, token_from_body
from .webapp_index import index_html
from .webapp_jobs import _cancel_job_payload, _job_status_payload, _start_job_payload
from .webapp_params import _query_payload
from .webapp_reports import _download_payload, _heatmap_payload, _merge_payload, _result_payload, _schema_payload, _status_payload, _temporal_payload
from .webapp_scan_payloads import _compare_payload, _plan_payload, _scan_payload

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

def validate_host(host: str, *, allow_lan: bool = False) -> None:
    if not allow_lan and host not in LOCAL_HOSTS:
        raise ValueError("local_only_required: local web app binds to localhost by default; pass --allow-lan to bind elsewhere")

def build_server(
    host: str,
    port: int,
    *,
    default_folder: Path | None = None,
    allow_lan: bool = False,
) -> ThreadingHTTPServer:
    validate_host(host, allow_lan=allow_lan)
    session_token = uuid.uuid4().hex

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            parsed = urlparse(self.path)
            if parsed.path in MUTATING_ENDPOINTS:
                self._send_json({"error": "method_not_allowed", "method": "GET", "required_method": "POST"}, status=405)
                return
            if parsed.path == "/api/schema":
                self._send_json(_schema_payload(session_token=session_token))
                return
            if parsed.path == "/api/result":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                self._send_json(_result_payload(parsed.query))
                return
            if parsed.path == "/api/download":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                status, body, filename, content_type, error = _download_payload(parsed.query)
                if status != 200:
                    self._send_json({"error": error}, status=status)
                    return
                self._send_download(body, filename=filename, content_type=content_type)
                return
            if parsed.path == "/api/compare":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                self._send_json(_compare_payload(parsed.query, default_folder=default_folder))
                return
            if parsed.path == "/api/status":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                self._send_json(_status_payload(parsed.query))
                return
            if parsed.path == "/api/job/status":
                self._send_json(_job_status_payload(parsed.query))
                return
            if parsed.path == "/api/heatmap":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                self._send_png(_heatmap_payload(parsed.query))
                return
            self._send_html(index_html(session_token, language=_index_language(parsed.query)))

        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            parsed = urlparse(self.path)
            if parsed.path not in MUTATING_ENDPOINTS:
                self._send_json({"error": "method_not_allowed", "method": "POST"}, status=405)
                return
            payload = self._read_json_body()
            if payload is None:
                return
            header_token = self.headers.get("X-Deepfake-Lens-Token", "")
            if header_token != session_token and token_from_body(payload) != session_token:
                self._send_json({"error": "csrf_required"}, status=403)
                return
            violation = path_violation(payload, default_folder=default_folder)
            if violation is not None:
                self._send_json(violation, status=403)
                return
            query = payload_to_query(payload)
            if parsed.path == "/api/scan":
                self._send_json(_scan_payload(query, default_folder=default_folder))
                return
            if parsed.path == "/api/plan":
                self._send_json(_plan_payload(query, default_folder=default_folder))
                return
            if parsed.path == "/api/merge":
                self._send_json(_merge_payload(query))
                return
            if parsed.path == "/api/temporal":
                self._send_json(_temporal_payload(query))
                return
            if parsed.path == "/api/job/start":
                self._send_json(_start_job_payload(query, default_folder=default_folder))
                return
            if parsed.path == "/api/job/cancel":
                self._send_json(_cancel_job_payload(query))
                return

        def log_message(self, format: str, *args) -> None:  # noqa: A002 - BaseHTTPRequestHandler API
            return

        def _send_json(self, payload: dict[str, object], *, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, object] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json({"error": "invalid_content_length"}, status=400)
                return None
            if length <= 0 or length > 1_000_000:
                self._send_json({"error": "invalid_json_body"}, status=400)
                return None
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json({"error": "invalid_json_body", "detail": str(exc)}, status=400)
                return None
            if not isinstance(payload, dict):
                self._send_json({"error": "json_body_must_be_object"}, status=400)
                return None
            return {str(key): value for key, value in payload.items()}

        def _send_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_png(self, payload: tuple[int, bytes, str]) -> None:
            status, body, message = payload
            self.send_response(status)
            self.send_header("Content-Type", "image/png" if status == 200 else "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if message:
                self.send_header("X-Deepfake-Lens-Error", message)
            self.end_headers()
            self.wfile.write(body)

        def _send_download(self, body: bytes, *, filename: str, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(filename)}")
            self.end_headers()
            self.wfile.write(body)

    return ThreadingHTTPServer((host, port), Handler)

def _index_language(query: str) -> str:
    requested = parse_qs(query).get("lang", ["en"])[0].lower()
    return "ko" if requested == "ko" else "en"

def run_server(host: str, port: int, *, default_folder: Path | None = None, allow_lan: bool = False) -> None:
    server = build_server(host, port, default_folder=default_folder, allow_lan=allow_lan)
    print(f"Deepfake Lens local web app: http://{host}:{port}")
    server.serve_forever()
