from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit


REF_PATTERN: Final = re.compile(r'^\s*(e\d+)\s+([a-z]+)\s+"([^"]*)"', re.MULTILINE)


@dataclass(frozen=True, slots=True)
class QaConfig:
    app_url: str
    app_port: int
    cdp_port: int
    evidence_dir: Path
    language: str
    fixture_folder: Path
    repo_root: Path
    scan_timeout_ms: int

    @property
    def origin(self) -> str:
        parsed = urlsplit(self.app_url)
        return f"{parsed.scheme}://{parsed.hostname}:{self.app_port}"

    @property
    def page_url(self) -> str:
        return f"{self.origin}/?lang={self.language}"


class QaCommandError(RuntimeError):
    pass


class CommandRunner:
    config: QaConfig
    browser_home: Path
    commands_log: Path
    env: dict[str, str]
    timeout_seconds: float

    def __init__(
        self,
        config: QaConfig,
        browser_home: Path,
        timeout_seconds: float | None = None,
    ) -> None:
        self.config = config
        self.browser_home = browser_home.resolve()
        self.commands_log = config.evidence_dir / "commands.log"
        self.timeout_seconds = timeout_seconds or max(90.0, config.scan_timeout_ms / 1000 + 15)
        self.env = os.environ.copy()
        self.env.update(
            {
                "AGBROWSE_UPDATE_CHECK": "0",
                "BROWSER_AGENT_HOME": str(self.browser_home),
                "CDP_PORT": str(config.cdp_port),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": str(config.repo_root),
            }
        )

    def run(self, command: list[str], artifact: Path | None = None) -> str:
        try:
            completed = subprocess.run(
                command,
                cwd=self.config.repo_root,
                env=self.env,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            output = _timeout_output(exc)
            self._record(command, None, artifact, output, timed_out=True)
            raise QaCommandError(
                f"command timeout ({self.timeout_seconds}s): {shlex.join(command)}"
            ) from exc
        output = completed.stdout + completed.stderr
        self._record(command, completed.returncode, artifact, output, timed_out=False)
        if completed.returncode != 0:
            raise QaCommandError(
                f"command failed ({completed.returncode}): {shlex.join(command)}"
            )
        return output.strip()

    def _record(
        self,
        command: list[str],
        returncode: int | None,
        artifact: Path | None,
        output: str,
        *,
        timed_out: bool,
    ) -> None:
        status = "timeout" if timed_out else f"exit={returncode}"
        with self.commands_log.open("a", encoding="utf-8") as journal:
            _ = journal.write(f"$ {shlex.join(command)}\n{status}\n")
        if artifact is not None:
            _ = artifact.write_text(output or "(no output)\n", encoding="utf-8")

    def json(self, command: list[str]) -> dict[str, object]:
        payload: object = json.loads(self.run(command))
        if not isinstance(payload, dict):
            raise QaCommandError(f"expected JSON object: {shlex.join(command)}")
        return {str(key): value for key, value in payload.items()}


def find_ref(snapshot: str, role: str, labels: tuple[str, ...]) -> str:
    for match in REF_PATTERN.finditer(snapshot):
        ref, row_role, label = match.groups()
        if row_role == role and label in labels:
            return ref
    raise QaCommandError(f"snapshot missing {role}: {labels}")


def _timeout_output(exc: subprocess.TimeoutExpired) -> str:
    parts: list[str] = []
    for value in (exc.stdout, exc.stderr):
        if isinstance(value, bytes):
            parts.append(value.decode(errors="replace"))
        elif isinstance(value, str):
            parts.append(value)
    return "".join(parts)
