from __future__ import annotations

import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

from deepfake_lens.webapp import build_server


class RunningServer:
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


def schema_token(base_url: str) -> str:
    with urlopen(f"{base_url}/api/schema", timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return str(payload.get("session_token", ""))


def post_json(base_url: str, path: str, payload: dict[str, object], *, token: str) -> dict[str, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Deepfake-Lens-Token"] = token
    request = Request(f"{base_url}{path}", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))
