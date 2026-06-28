from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs

from .webapp_scan_payloads import _scan_payload

_JOBS: dict[str, dict[str, object]] = {}
_JOBS_LOCK = threading.Lock()

def _start_job_payload(query: str, *, default_folder: Path | None) -> dict[str, object]:
    job_id = uuid.uuid4().hex[:12]
    with _JOBS_LOCK:
        _JOBS[job_id] = {"id": job_id, "status": "queued", "created_at": time.time(), "cancel_requested": False}
    thread = threading.Thread(target=_run_scan_job, args=(job_id, query, default_folder), daemon=True)
    thread.start()
    return {"job_id": job_id, "status": "queued"}

def _job_status_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    job_id = params.get("id", [""])[0]
    with _JOBS_LOCK:
        job = dict(_JOBS.get(job_id, {}))
    if job:
        return job
    return _terminal_job_error(job_id)

def _cancel_job_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    job_id = params.get("id", [""])[0]
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return _terminal_job_error(job_id)
        job["cancel_requested"] = True
        if job.get("status") in {"queued", "running"}:
            job["status"] = "cancel_requested"
        return dict(job)

def _terminal_job_error(job_id: str) -> dict[str, object]:
    if not job_id:
        return {"id": "", "status": "failed", "error": "missing job id"}
    return {"id": job_id, "status": "failed", "error": "job not found"}

def _run_scan_job(job_id: str, query: str, default_folder: Path | None) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job and job.get("cancel_requested"):
            job["status"] = "cancelled"
            return
        if job:
            job["status"] = "running"
            job["started_at"] = time.time()
    payload = _scan_payload(query, default_folder=default_folder)
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return
        job["finished_at"] = time.time()
        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["result"] = {"error": "cancel requested after scan started; result discarded"}
        elif "error" in payload:
            job["status"] = "failed"
            job["result"] = payload
        else:
            job["status"] = "complete"
            job["result"] = payload
