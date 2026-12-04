from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, quote, urlparse

from .json_types import object_value
from .web_security import MUTATING_ENDPOINTS, path_violation, payload_to_query, token_from_body
from .webapp_errors import WebPayload, web_error
from .webapp_index import index_html
from .webapp_jobs import LocalJobStore, _cancel_job_payload, _compute_capacity_error, _job_status_payload, _start_job_payload
from .webapp_params import ResourceParameterError, _query_payload
from .webapp_reports import _download_payload, _heatmap_payload, _merge_payload, _result_payload, _schema_payload, _status_payload, _temporal_payload
from .webapp_scan_payloads import _compare_payload, _plan_payload, _scan_payload

LOCAL_HOSTS = {"127.0.0.1", "localhost"}

def validate_host(host: str, *, allow_lan: bool = False) -> None:
    del allow_lan
    if host not in LOCAL_HOSTS:
        raise ValueError("local_only_required: this pilot web app only binds to localhost")


class LocalReviewServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], handler: type[BaseHTTPRequestHandler], job_store: LocalJobStore) -> None:
        self.job_store = job_store
        super().__init__(server_address, handler)

    def server_close(self) -> None:
        self.job_store.close()
        super().server_close()

def build_server(
    host: str,
    port: int,
    *,
    default_folder: Path | None = None,
    allow_lan: bool = False,
) -> ThreadingHTTPServer:
    validate_host(host, allow_lan=allow_lan)
    session_token = uuid.uuid4().hex
    job_store = LocalJobStore()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if not self._validate_request_boundary():
                return
            parsed = urlparse(self.path)
            if parsed.path in MUTATING_ENDPOINTS:
                self._send_json(
                    web_error(
                        "method_not_allowed",
                        "This local web endpoint requires POST.",
                        {"method": "GET", "required_method": "POST"},
                    ),
                    status=405,
                )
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
                    self._send_json(error or web_error("download_failed", "Download failed."), status=status)
                    return
                self._send_download(body, filename=filename, content_type=content_type)
                return
            if parsed.path == "/api/status":
                violation = path_violation(_query_payload(parsed.query), default_folder=default_folder)
                if violation is not None:
                    self._send_json(violation, status=403)
                    return
                self._send_json(_status_payload(parsed.query))
                return
            if parsed.path == "/api/job/status":
                self._send_json(_job_status_payload(parsed.query, store=job_store))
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
            if not self._validate_request_boundary():
                return
            parsed = urlparse(self.path)
            if parsed.path not in MUTATING_ENDPOINTS:
                self._send_json(
                    web_error(
                        "method_not_allowed",
                        "This local web endpoint does not accept POST.",
                        {"method": "POST", "required_method": "GET"},
                    ),
                    status=405,
                )
                return
            payload = self._read_json_body()
            if payload is None:
                return
            header_token = self.headers.get("X-Deepfake-Lens-Token", "")
            if header_token != session_token and token_from_body(payload) != session_token:
                self._send_json(
                    web_error("csrf_required", "Mutating local web requests require the session CSRF token."),
                    status=403,
                )
                return
            violation = path_violation(payload, default_folder=default_folder)
            if violation is not None:
                self._send_json(violation, status=403)
                return
            query = payload_to_query(payload)
            if parsed.path == "/api/scan":
                self._send_admitted_compute(lambda: _scan_payload(query, default_folder=default_folder))
                return
            if parsed.path == "/api/compare":
                self._send_admitted_compute(lambda: _compare_payload(query, default_folder=default_folder))
                return
            if parsed.path == "/api/plan":
                try:
                    self._send_json(_plan_payload(query, default_folder=default_folder))
                except ResourceParameterError as exc:
                    self._send_json(exc.to_payload(), status=400)
                return
            if parsed.path == "/api/merge":
                self._send_json(_merge_payload(query))
                return
            if parsed.path == "/api/temporal":
                self._send_json(_temporal_payload(query))
                return
            if parsed.path == "/api/job/start":
                try:
                    job_payload = _start_job_payload(query, default_folder=default_folder, store=job_store)
                except ResourceParameterError as exc:
                    self._send_json(exc.to_payload(), status=400)
                    return
                status = 429 if job_payload.get("error") in {"compute_capacity_exceeded", "job_queue_full"} else 200
                self._send_json(job_payload, status=status)
                return
            if parsed.path == "/api/job/cancel":
                self._send_json(_cancel_job_payload(query, store=job_store))
                return

        def log_message(self, format: str, *args) -> None:  # noqa: A002 - BaseHTTPRequestHandler API
            return

        def _validate_request_boundary(self) -> bool:
            port = cast(LocalReviewServer, self.server).server_port
            authorities = {f"127.0.0.1:{port}", f"localhost:{port}"}
            host_header = self.headers.get("Host", "").strip().lower()
            if host_header not in authorities:
                self._send_json(
                    web_error(
                        "request_host_not_allowed",
                        "Local review requests require the server's exact loopback host and port.",
                    ),
                    status=403,
                )
                return False
            origins = {f"http://{authority}" for authority in authorities}
            origin = self.headers.get("Origin", "").strip().lower()
            if origin and origin not in origins:
                self._send_json(
                    web_error(
                        "request_origin_not_allowed",
                        "Cross-origin requests are not allowed by the local review server.",
                    ),
                    status=403,
                )
                return False
            referer = self.headers.get("Referer", "").strip()
            if referer:
                parsed_referer = urlparse(referer)
                referer_origin = f"{parsed_referer.scheme.lower()}://{parsed_referer.netloc.lower()}"
                if referer_origin not in origins:
                    self._send_json(
                        web_error(
                            "request_origin_not_allowed",
                            "Cross-origin requests are not allowed by the local review server.",
                        ),
                        status=403,
                    )
                    return False
            return True

        def _send_json(self, payload: WebPayload, *, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_admitted_compute(self, operation: Callable[[], WebPayload]) -> None:
            admission = job_store.compute_admission
            if not admission.try_acquire():
                self._send_json(_compute_capacity_error(admission.maximum), status=429)
                return
            try:
                self._send_json(operation())
            except ResourceParameterError as exc:
                self._send_json(exc.to_payload(), status=400)
            finally:
                admission.release()

        def _read_json_body(self) -> dict[str, object] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(
                    web_error(
                        "invalid_json_body",
                        "POST requests require a valid JSON body length.",
                        {"reason": "invalid_content_length"},
                    ),
                    status=400,
                )
                return None
            if length <= 0 or length > 1_000_000:
                self._send_json(
                    web_error("invalid_json_body", "POST requests require a non-empty JSON body."),
                    status=400,
                )
                return None
            try:
                raw_payload: object = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(
                    web_error("invalid_json_body", "POST body must be valid JSON.", {"detail": str(exc)}),
                    status=400,
                )
                return None
            if not isinstance(raw_payload, dict):
                self._send_json(
                    web_error("json_body_must_be_object", "POST JSON body must be an object."),
                    status=400,
                )
                return None
            return object_value(raw_payload)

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

    return LocalReviewServer((host, port), Handler, job_store)

def _index_language(query: str) -> str:
    requested = parse_qs(query).get("lang", ["en"])[0].lower()
    return "ko" if requested == "ko" else "en"

def run_server(host: str, port: int, *, default_folder: Path | None = None, allow_lan: bool = False) -> None:
    server = build_server(host, port, default_folder=default_folder, allow_lan=allow_lan)
    print(f"Deepfake Lens local web app: http://{host}:{port}")
    server.serve_forever()
