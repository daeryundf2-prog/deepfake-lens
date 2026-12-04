from __future__ import annotations

import socket
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Final
from typing import Protocol


PROBE_TIMEOUT_SECONDS: Final = 5.0


class RuntimeConfig(Protocol):
    @property
    def app_port(self) -> int: ...

    @property
    def cdp_port(self) -> int: ...

    @property
    def fixture_folder(self) -> Path: ...

    @property
    def repo_root(self) -> Path: ...


def assert_ports_free(config: RuntimeConfig) -> None:
    busy = [port for port in (config.app_port, config.cdp_port) if port_listens(port)]
    if busy:
        raise RuntimeError(f"selected ports already listen: {busy}")


def start_server(config: RuntimeConfig, server_log: Path) -> subprocess.Popen[bytes]:
    command = [
        sys.executable,
        "-m",
        "deepfake_lens",
        "web",
        "--folder",
        str(config.fixture_folder),
        "--host",
        "127.0.0.1",
        "--port",
        str(config.app_port),
    ]
    _ = server_log.write_text(f"$ {shlex.join(command)}\n", encoding="utf-8")
    output = server_log.open("ab")
    try:
        return subprocess.Popen(
            command,
            cwd=config.repo_root,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    finally:
        output.close()


def wait_for_server(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"web server exited early: {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (TimeoutError, urllib.error.URLError, OSError):
            time.sleep(0.2)
    raise RuntimeError(f"web server did not become ready: {url}")


def listener_pids(port: int) -> tuple[int, ...]:
    try:
        completed = subprocess.run(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            check=False,
            timeout=PROBE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"listener probe timeout: port {port}") from exc
    if completed.returncode not in (0, 1):
        raise RuntimeError(
            f"listener probe failed: port {port}, return code {completed.returncode}"
        )
    return tuple(
        int(line)
        for line in completed.stdout.splitlines()
        if line.strip().isdigit()
    )


def port_listens(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def terminate_owned(process: subprocess.Popen[bytes] | None) -> str:
    if process is None:
        return "not-started"
    if process.poll() is not None:
        return f"already-exited:{process.returncode}"
    process.terminate()
    try:
        _ = process.wait(timeout=10)
        return f"terminated:{process.returncode}"
    except subprocess.TimeoutExpired:
        process.kill()
        _ = process.wait(timeout=10)
        return f"killed:{process.returncode}"
