from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final, Protocol


REPO_ROOT: Final = Path(__file__).resolve().parents[1]


class RuntimePaths(Protocol):
    @property
    def out(self) -> Path: ...

    @property
    def browser_dir(self) -> Path: ...


class ServerProcess(Protocol):
    returncode: int | None

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def assert_no_runtime_residue(output_path: Path) -> None:
    residue = runtime_residue()
    output_path.write_text("\n".join(residue) + ("\n" if residue else "clean\n"), encoding="utf-8")
    if residue:
        raise AssertionError("pre-existing runtime residue blocks browser QA: " + "; ".join(residue))


def cleanup_runtime(paths: RuntimePaths, server_proc: ServerProcess) -> list[str]:
    lines: list[str] = []
    if server_proc.poll() is None:
        server_proc.terminate()
        try:
            _ = server_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server_proc.kill()
            _ = server_proc.wait(timeout=10)
            lines.append("server_killed=true")
    lines.append(f"server_returncode={server_proc.returncode}")
    completed = subprocess.run(["agbrowse", "stop"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    lines.append(f"agbrowse_stop_returncode={completed.returncode}")
    if completed.stdout.strip():
        lines.append(completed.stdout.strip())
    residue = runtime_residue()
    lines.append("runtime_residue=" + ("; ".join(residue) if residue else "none"))
    receipt = "\n".join(lines) + "\n"
    for target in (paths.browser_dir / "final-cleanup.txt", paths.browser_dir / "cleanup.txt", paths.out / "cleanup-receipt.txt"):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(receipt, encoding="utf-8")
    return residue


def runtime_residue() -> list[str]:
    residue = residue_for_port("8765", "tcp:8765") + residue_for_port("9222", "cdp:9222")
    browser_lines = browser_agent_process_lines()
    if browser_lines:
        residue.append("browser-agent-process=" + " | ".join(browser_lines))
    return residue


def residue_for_port(port: str, label: str) -> list[str]:
    completed = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return []
    return [label + "=" + completed.stdout.strip().replace("\n", " | ")]


def browser_agent_process_lines() -> list[str]:
    completed = subprocess.run(["pgrep", "-fl", "agbrowse|browser-agent"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return []
    lines: list[str] = []
    for line in completed.stdout.splitlines():
        if "agbrowse" in line or ".browser-agent/browser-profile" in line:
            lines.append(line)
    return lines
