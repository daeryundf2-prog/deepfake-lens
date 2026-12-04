#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.deepfake_metric_delta import build_metric_delta_report, metric_delta_failure


JsonObject = dict[str, object]
TASK_LINE_RE = re.compile(r"^- \[(?P<mark>[ xX])\] T?(?P<number>\d+)\. (?P<title>.+)$")
WAVE_LINE_RE = re.compile(r"^- \[(?P<mark>[ xX])\] W(?P<number>\d+)\s+(?P<title>.+)$")
RED_TOKENS = ("red",)
GREEN_TOKENS = (
    "artifact-validation",
    "basedpyright",
    "benchmark",
    "command-help",
    "compile",
    "diff-check",
    "focused",
    "green",
    "inventory",
    "json-validation",
    "quality",
    "readiness",
    "release",
    "ruff",
    "scorecard",
    "stale-dod",
    "tests",
    "unittest",
    "validate",
    "validation",
    "verification",
)
MANUAL_TOKENS = ("http", "manual", "pane", "review", "tmux")
DOWNGRADE_TOKENS = ("claim", "downgrade", "unsupported", "sample", "readiness")


@dataclass(frozen=True, slots=True)
class PlanTask:
    number: int
    title: str
    checked: bool


@dataclass(frozen=True, slots=True)
class TaskEvidence:
    plan_task: PlanTask | None
    files: tuple[Path, ...]
    red: tuple[str, ...]
    automated: tuple[str, ...]
    manual: tuple[str, ...]
    cleanup: tuple[str, ...]
    downgrade: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.missing


def _parse_plan(path: Path) -> dict[int, PlanTask]:
    tasks: dict[int, PlanTask] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        match = TASK_LINE_RE.match(stripped) or WAVE_LINE_RE.match(stripped)
        if match is None:
            continue
        number = int(match.group("number"))
        tasks[number] = PlanTask(
            number=number,
            title=match.group("title").strip(),
            checked=match.group("mark").lower() == "x",
        )
    return tasks


def _names_with_tokens(files: tuple[Path, ...], tokens: tuple[str, ...]) -> tuple[str, ...]:
    names = []
    for path in files:
        name = path.name.lower()
        if any(token in name for token in tokens):
            names.append(path.name)
    return tuple(sorted(names))


def _has_docs_artifact_exemption(task_number: int, files: tuple[Path, ...]) -> bool:
    if task_number != 1:
        return False
    return any("inventory" in path.name.lower() or "stale-dod" in path.name.lower() for path in files)


def _has_baseline_artifact_exemption(task_number: int, files: tuple[Path, ...]) -> bool:
    if task_number != 0:
        return False
    return any("baseline" in path.name.lower() or "manifest-authority" in path.name.lower() for path in files)


def _has_red_evidence_exemption(
    task_number: int,
    plan_task: PlanTask | None,
    files: tuple[Path, ...],
) -> bool:
    if _has_docs_artifact_exemption(task_number, files) or _has_baseline_artifact_exemption(task_number, files):
        return True
    if plan_task is None:
        return False
    title = plan_task.title.casefold()
    return "run full validation" in title or "produce final scored review" in title


def _artifact_records_failure(path: Path) -> bool:
    if path.suffix.casefold() != ".json":
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    failure_states = {"block", "blocked", "fail", "failed", "reject", "rejected"}
    for key in ("status", "verdict", "result", "recommendation"):
        value = payload.get(key)
        if isinstance(value, str) and value.casefold() in failure_states:
            return True
    blockers = payload.get("blockers")
    if isinstance(blockers, list) and blockers:
        return True
    review = payload.get("userOutcomeReview")
    return isinstance(review, dict) and review.get("approvalBlockedByEvidencePackage") is True


def _failure_artifact_names(files: tuple[Path, ...]) -> tuple[str, ...]:
    return tuple(sorted({path.name for path in files if _artifact_records_failure(path)}))


def _task_evidence(task_number: int, plan_task: PlanTask | None, evidence_root: Path) -> TaskEvidence:
    files = tuple(sorted(_evidence_files(task_number, plan_task, evidence_root), key=lambda path: path.name))
    red = tuple(sorted(set(_names_with_tokens(files, RED_TOKENS)) | set(_failure_artifact_names(files))))
    automated = _names_with_tokens(files, GREEN_TOKENS)
    manual = _names_with_tokens(files, MANUAL_TOKENS)
    cleanup = _names_with_tokens(files, ("cleanup",))
    downgrade = _names_with_tokens(files, DOWNGRADE_TOKENS)
    missing: list[str] = []
    if plan_task is None:
        missing.append("plan_task")
    elif not plan_task.checked:
        missing.append("plan_checkbox_checked")
    if not files:
        missing.append("evidence_files")
    if not red and not _has_red_evidence_exemption(task_number, plan_task, files):
        missing.append("red_or_no_code_exemption")
    if not automated:
        missing.append("automated_green")
    if not manual:
        missing.append("manual_qa")
    return TaskEvidence(
        plan_task=plan_task,
        files=files,
        red=red,
        automated=automated,
        manual=manual,
        cleanup=cleanup,
        downgrade=downgrade,
        missing=tuple(missing),
    )


def _evidence_files(task_number: int, plan_task: PlanTask | None, evidence_root: Path) -> tuple[Path, ...]:
    wave_root = evidence_root / f"wave-{task_number}"
    if plan_task is not None and wave_root.is_dir():
        return _regular_files(wave_root)
    if task_number == 11:
        validation_root = evidence_root / "final-validation"
        if validation_root.is_dir() and not validation_root.is_symlink():
            return _regular_files(validation_root)
    if task_number == 12:
        review_names = ("changed-files.md", "final-review.json", "final-review.md", "remaining-risks.md", "scorecard.md")
        return tuple(
            sorted(
                path
                for name in review_names
                if (path := evidence_root / name).is_file() and not path.is_symlink()
            )
        )
    task_roots = {
        *evidence_root.glob(f"task-{task_number}-*"),
        *evidence_root.glob(f"task-{task_number:02d}-*"),
    }
    files: set[Path] = set()
    for path in task_roots:
        if path.is_file() and not path.is_symlink():
            files.add(path)
        elif path.is_dir() and not path.is_symlink():
            files.update(_regular_files(path))
    return tuple(sorted(files))


def _regular_files(root: Path) -> tuple[Path, ...]:
    return tuple(
        path
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    )


def _task_payload(task_number: int, evidence: TaskEvidence) -> JsonObject:
    plan_task = evidence.plan_task
    return {
        "task": task_number,
        "title": "" if plan_task is None else plan_task.title,
        "plan_checked": False if plan_task is None else plan_task.checked,
        "status": "pass" if evidence.passed else "fail",
        "missing": list(evidence.missing),
        "files": [path.name for path in evidence.files],
        "red_or_exemption_evidence": list(evidence.red)
        or (
            ["red-evidence-exemption"]
            if _has_red_evidence_exemption(task_number, plan_task, evidence.files)
            else []
        ),
        "automated_evidence": list(evidence.automated),
        "manual_qa_evidence": list(evidence.manual),
        "cleanup_evidence": list(evidence.cleanup),
        "downgrade_or_claim_boundary_evidence": list(evidence.downgrade),
    }


def build_manifest(plan: Path, evidence_root: Path, task_count: int) -> JsonObject:
    tasks = _parse_plan(plan)
    rows = []
    failures = 0
    task_numbers = range(0, task_count) if 0 in tasks else range(1, task_count + 1)
    for task_number in task_numbers:
        evidence = _task_evidence(task_number, tasks.get(task_number), evidence_root)
        if not evidence.passed:
            failures += 1
        rows.append(_task_payload(task_number, evidence))
    return {
        "version": "deepfake-lens-gap-closure-evidence-manifest-v1",
        "status": "fail" if failures else "pass",
        "plan": str(plan),
        "evidence_root": str(evidence_root),
        "summary": {"tasks": task_count, "passed": task_count - failures, "failed": failures},
        "tasks": rows,
    }


def write_json(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_markdown(path: Path, payload: JsonObject) -> None:
    rows = payload["tasks"]
    lines = [
        "# Deepfake Lens Gap Closure Evidence Manifest",
        "",
        f"- Status: `{payload['status']}`",
        f"- Plan: `{payload['plan']}`",
        f"- Evidence root: `{payload['evidence_root']}`",
        "",
        "| Task | Status | Missing | Automated | Manual QA |",
        "| --- | --- | --- | --- | --- |",
    ]
    if not isinstance(rows, list):
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        missing = ", ".join(str(item) for item in row.get("missing", [])) or "-"
        automated = len(row.get("automated_evidence", [])) if isinstance(row.get("automated_evidence"), list) else 0
        manual = len(row.get("manual_qa_evidence", [])) if isinstance(row.get("manual_qa_evidence"), list) else 0
        lines.append(f"| {row.get('task', '')} | `{row.get('status', '')}` | {missing} | {automated} | {manual} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify Deepfake Lens gap-closure evidence coverage.")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--tasks", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, required=True)
    parser.add_argument("--require-metric-delta", action="store_true")
    parser.add_argument("--metric-baseline", type=Path)
    parser.add_argument("--metric-current", type=Path, action="append", default=[])
    parser.add_argument("--metric-delta-out", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = build_manifest(args.plan, args.evidence_root, args.tasks)
    if args.require_metric_delta or args.metric_baseline or args.metric_current:
        if args.metric_baseline is None or not args.metric_current:
            metric_delta = metric_delta_failure("missing_metric_delta_inputs", "--metric-baseline and --metric-current are required")
        else:
            metric_delta = build_metric_delta_report(args.metric_baseline, args.metric_current)
        payload["metric_delta"] = metric_delta
        if metric_delta["status"] != "pass":
            payload["status"] = "fail"
        if args.metric_delta_out:
            write_json(args.metric_delta_out, metric_delta)
    write_json(args.out, payload)
    write_markdown(args.md_out, payload)
    return 0 if payload["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
