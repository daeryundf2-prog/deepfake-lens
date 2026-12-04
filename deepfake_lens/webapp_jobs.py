from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs

from .webapp_errors import web_error
from .scan.web_payloads import _scan_payload, _validate_scan_resource_params
from .webapp_params import MAX_CONCURRENT_WEB_COMPUTE

ACTIVE_JOB_STATUSES = {"queued", "running", "cancel_requested"}
TERMINAL_JOB_STATUSES = {"cancelled", "complete", "failed"}
DEFAULT_CLOSE_JOIN_TIMEOUT_SECONDS: Final = 1.0
class ComputeAdmission:
    def __init__(self, maximum: int) -> None:
        self.maximum = maximum
        self._semaphore = threading.BoundedSemaphore(maximum)

    def try_acquire(self) -> bool:
        return self._semaphore.acquire(blocking=False)

    def release(self) -> None:
        self._semaphore.release()


def _compute_capacity_error(maximum: int) -> dict[str, object]:
    return {
        "error": "compute_capacity_exceeded",
        "message": "The local compute budget is fully occupied. Wait for active review work to finish.",
        "reason": "server_compute_budget",
        "maximum": maximum,
    }


class LocalJobStore:
    def __init__(
        self,
        *,
        max_active_jobs: int = MAX_CONCURRENT_WEB_COMPUTE,
        max_retained_jobs: int = 32,
        terminal_ttl_seconds: float = 15 * 60,
        close_join_timeout_seconds: float = DEFAULT_CLOSE_JOIN_TIMEOUT_SECONDS,
    ) -> None:
        self.max_active_jobs = max_active_jobs
        self.max_retained_jobs = max_retained_jobs
        self.terminal_ttl_seconds = terminal_ttl_seconds
        self.close_join_timeout_seconds = max(0.0, close_join_timeout_seconds)
        self.compute_admission = ComputeAdmission(max_active_jobs)
        self.jobs: dict[str, dict[str, object]] = {}
        self.lock = threading.Lock()
        self.cancel_events: dict[str, threading.Event] = {}
        self.threads: dict[str, threading.Thread] = {}
        self.closed = False
        self.shutdown_incomplete = False

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for event in self.cancel_events.values():
                event.set()
            threads = tuple(self.threads.items())
        deadline = time.monotonic() + self.close_join_timeout_seconds
        for _, thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0.0, deadline - time.monotonic()))
        with self.lock:
            live_job_ids = {
                job_id for job_id, thread in threads if thread.is_alive()
            }
            self.shutdown_incomplete = bool(live_job_ids)
            for job_id in live_job_ids:
                job = self.jobs.get(job_id)
                if job is not None:
                    job["shutdown_incomplete"] = True
            if not live_job_ids:
                self.threads.clear()
                self.cancel_events.clear()
                self.jobs.clear()


_DEFAULT_JOB_STORE = LocalJobStore()
_JOBS = _DEFAULT_JOB_STORE.jobs
_JOBS_LOCK = _DEFAULT_JOB_STORE.lock


def _start_job_payload(
    query: str,
    *,
    default_folder: Path | None,
    store: LocalJobStore = _DEFAULT_JOB_STORE,
) -> dict[str, object]:
    _validate_scan_resource_params(query)
    job_id = uuid.uuid4().hex[:12]
    with store.lock:
        _purge_jobs_locked(store)
        if store.closed:
            return dict(web_error("job_store_closed", "This local review session has already closed."))
        active_jobs = sum(job.get("status") in ACTIVE_JOB_STATUSES for job in store.jobs.values())
        if active_jobs >= store.max_active_jobs or len(store.jobs) >= store.max_retained_jobs:
            return dict(
                web_error(
                    "job_queue_full",
                    "The local scan queue is full. Wait for active review work to finish.",
                    {"reason": "local_resource_limit"},
                )
            )
        if not store.compute_admission.try_acquire():
            return _compute_capacity_error(store.compute_admission.maximum)
        store.jobs[job_id] = {
            "id": job_id,
            "status": "queued",
            "created_at": time.time(),
            "cancel_requested": False,
        }
        store.cancel_events[job_id] = threading.Event()
        thread = threading.Thread(
            target=_run_scan_job,
            args=(job_id, query, default_folder, store),
            daemon=True,
            name=f"deepfake-lens-scan-{job_id}",
        )
        store.threads[job_id] = thread
        try:
            thread.start()
        except RuntimeError:
            _ = store.jobs.pop(job_id, None)
            _ = store.cancel_events.pop(job_id, None)
            _ = store.threads.pop(job_id, None)
            store.compute_admission.release()
            return dict(web_error("job_start_failed", "The local scan job could not be started."))
    return {"job_id": job_id, "status": "queued"}


def _job_status_payload(
    query: str,
    *,
    store: LocalJobStore = _DEFAULT_JOB_STORE,
) -> dict[str, object]:
    params = parse_qs(query)
    job_id = params.get("id", [""])[0]
    with store.lock:
        _purge_jobs_locked(store)
        job = dict(store.jobs.get(job_id, {}))
    if job:
        return job
    return _terminal_job_error(job_id)


def _cancel_job_payload(
    query: str,
    *,
    store: LocalJobStore = _DEFAULT_JOB_STORE,
) -> dict[str, object]:
    params = parse_qs(query)
    job_id = params.get("id", [""])[0]
    with store.lock:
        _purge_jobs_locked(store)
        job = store.jobs.get(job_id)
        if not job:
            return _terminal_job_error(job_id)
        if job.get("status") in TERMINAL_JOB_STATUSES:
            return dict(job)
        job["cancel_requested"] = True
        event = store.cancel_events.get(job_id)
        if event is not None:
            event.set()
        if job.get("status") in {"queued", "running"}:
            job["status"] = "cancel_requested"
        return dict(job)


def _terminal_job_error(job_id: str) -> dict[str, object]:
    if not job_id:
        return {
            "id": "",
            "status": "failed",
            **web_error("missing_job_id", "Job status requires a local job id.", {"field": "id"}),
        }
    return {
        "id": job_id,
        "status": "failed",
        **web_error("job_not_found", "Job id was not found in this local session.", {"field": "id"}),
    }


def _run_scan_job(
    job_id: str,
    query: str,
    default_folder: Path | None,
    store: LocalJobStore,
) -> None:
    try:
        with store.lock:
            job = store.jobs.get(job_id)
            event = store.cancel_events.get(job_id)
            if job is None or event is None:
                return
            if event.is_set():
                job["status"] = "cancelled"
                job["finished_at"] = time.time()
                _ = store.cancel_events.pop(job_id, None)
                _ = store.threads.pop(job_id, None)
                return
            job["status"] = "running"
            job["started_at"] = time.time()
        try:
            payload = _scan_payload(query, default_folder=default_folder, cancel_event=event)
        except Exception:  # noqa: BLE001 - this thread boundary must terminalize every unexpected scan failure.
            payload = web_error("scan_job_failed", "Scan job failed unexpectedly before producing a result.")
        with store.lock:
            job = store.jobs.get(job_id)
            event = store.cancel_events.pop(job_id, None)
            _ = store.threads.pop(job_id, None)
            if job is None:
                return
            job["finished_at"] = time.time()
            if event is None or event.is_set() or bool(job.get("cancel_requested")):
                job["status"] = "cancelled"
                job["result"] = web_error("job_cancelled", "Scan job was cancelled and its partial result was discarded.")
            elif "error" in payload:
                job["status"] = "failed"
                job["result"] = payload
            else:
                job["status"] = "complete"
                job["result"] = payload
    finally:
        store.compute_admission.release()


def _purge_jobs_locked(store: LocalJobStore) -> None:
    now = time.time()
    expired = [
        job_id
        for job_id, job in store.jobs.items()
        if job.get("status") in TERMINAL_JOB_STATUSES
        and now - _job_timestamp(job, now) >= store.terminal_ttl_seconds
    ]
    for job_id in expired:
        _ = store.jobs.pop(job_id, None)
        _ = store.cancel_events.pop(job_id, None)

    if len(store.jobs) < store.max_retained_jobs:
        return
    terminal_jobs = sorted(
        (
            (_job_timestamp(job, now), job_id)
            for job_id, job in store.jobs.items()
            if job.get("status") in TERMINAL_JOB_STATUSES
        )
    )
    while len(store.jobs) >= store.max_retained_jobs and terminal_jobs:
        _, job_id = terminal_jobs.pop(0)
        _ = store.jobs.pop(job_id, None)
        _ = store.cancel_events.pop(job_id, None)


def _job_timestamp(job: dict[str, object], default: float) -> float:
    value = job.get("finished_at", job.get("created_at", default))
    return float(value) if isinstance(value, int | float) else default
