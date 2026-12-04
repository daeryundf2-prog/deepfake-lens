from __future__ import annotations

import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from unittest.mock import patch

from deepfake_lens.audio import DEFAULT_MAX_ANALYSIS_SECONDS
from deepfake_lens.core_models import DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES
from deepfake_lens.core_worker import ScanCancelledError, _analyze_file_with_timeout
from deepfake_lens.pixel import DEFAULT_PIXEL_MAX_SIDE
from deepfake_lens.scan.web_payloads import _scan_payload
from deepfake_lens.webapp_jobs import LocalJobStore, _cancel_job_payload, _start_job_payload


class WebappJobStoreSecurityTest(unittest.TestCase):
    def test_no_timeout_analysis_is_interruptible_when_cancel_event_is_supplied(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media_path = root / "sample.mp4"
            media_path.write_bytes(b"not-a-real-video")
            cancel_event = threading.Event()
            process_started = threading.Event()
            process_stopped = threading.Event()

            class FakeProcess:
                exitcode = None

                def start(self) -> None:
                    process_started.set()

                def join(self, _timeout: float | None = None) -> None:
                    cancel_event.set()

                def is_alive(self) -> bool:
                    return not process_stopped.is_set()

                def terminate(self) -> None:
                    process_stopped.set()

                def kill(self) -> None:
                    process_stopped.set()

            class FakeContext:
                def Queue(self, *, maxsize: int) -> object:
                    del maxsize
                    return object()

                def Process(self, *, target: object, args: object) -> FakeProcess:
                    del target, args
                    return FakeProcess()

            with (
                patch("deepfake_lens.core_worker.mp.get_context", return_value=FakeContext()),
                self.assertRaises(ScanCancelledError),
            ):
                _analyze_file_with_timeout(
                    media_path,
                    root=root,
                    text_bytes=DEFAULT_TEXT_BYTES,
                    metadata_bytes=DEFAULT_METADATA_BYTES,
                    pixel_mode="off",
                    pixel_max_side=DEFAULT_PIXEL_MAX_SIDE,
                    heatmaps=False,
                    heatmap_dir=None,
                    model_path=None,
                    per_file_timeout_seconds=None,
                    audio_max_analysis_seconds=DEFAULT_MAX_ANALYSIS_SECONDS,
                    cancel_event=cancel_event,
                )

            self.assertTrue(process_started.is_set())
            self.assertTrue(process_stopped.is_set())

    def test_cancelled_scan_creates_no_cache_progress_or_save_artifacts(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_path = root / "result.json"
            cache_path = root / "cache.json"
            progress_path = root / "progress.jsonl"
            cancel_event = threading.Event()
            cancel_event.set()
            query = urlencode(
                {
                    "folder": str(root),
                    "save_path": str(save_path),
                    "cache": str(cache_path),
                    "progress_jsonl": str(progress_path),
                }
            )

            with self.assertRaises(ScanCancelledError):
                _scan_payload(query, default_folder=None, cancel_event=cancel_event)

            self.assertFalse(save_path.exists())
            self.assertFalse(cache_path.exists())
            self.assertFalse(progress_path.exists())

    def test_job_store_rejects_work_above_concurrency_limit(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4)
        started = threading.Event()
        release = threading.Event()

        def blocked_scan(
            _query: str,
            *,
            default_folder: Path | None,
            cancel_event: threading.Event | None = None,
        ) -> dict[str, object]:
            del default_folder
            del cancel_event
            started.set()
            release.wait(timeout=3)
            return {"summary": {"total": 0}, "items": []}

        with patch("deepfake_lens.webapp_jobs._scan_payload", side_effect=blocked_scan):
            first = _start_job_payload("folder=.", default_folder=None, store=store)
            self.assertTrue(started.wait(timeout=1))
            second = _start_job_payload("folder=.", default_folder=None, store=store)
            release.set()

        self.assertEqual(first["status"], "queued")
        self.assertEqual(second["error"], "job_queue_full")
        store.close()

    def test_closing_store_signals_and_joins_cooperative_worker(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4)
        started = threading.Event()
        stopped = threading.Event()

        def cooperative_scan(
            _query: str,
            *,
            default_folder: Path | None,
            cancel_event: threading.Event | None = None,
        ) -> dict[str, object]:
            del default_folder
            started.set()
            if cancel_event is None or not cancel_event.wait(timeout=3):
                raise AssertionError("worker did not receive cancellation")
            stopped.set()
            return {"summary": {"total": 0}, "items": []}

        with patch("deepfake_lens.webapp_jobs._scan_payload", side_effect=cooperative_scan):
            _start_job_payload("folder=.", default_folder=None, store=store)
            self.assertTrue(started.wait(timeout=1))
            store.close()

        self.assertTrue(stopped.is_set())
        with store.lock:
            self.assertFalse(any(thread.is_alive() for thread in store.threads.values()))
            self.assertEqual(store.jobs, {})

    def test_close_returns_with_live_records_when_worker_ignores_cancellation(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4, close_join_timeout_seconds=0.05)
        started = threading.Event()
        release = threading.Event()

        def uncooperative_scan(
            _query: str,
            *,
            default_folder: Path | None,
            cancel_event: threading.Event | None = None,
        ) -> dict[str, object]:
            del default_folder
            del cancel_event
            started.set()
            release.wait(timeout=3)
            return {"summary": {"total": 0}, "items": []}

        with patch("deepfake_lens.webapp_jobs._scan_payload", side_effect=uncooperative_scan):
            job = _start_job_payload("folder=.", default_folder=None, store=store)
            self.assertTrue(started.wait(timeout=1))

            before = time.monotonic()
            store.close()
            elapsed = time.monotonic() - before

            job_id = str(job["job_id"])
            with store.lock:
                self.assertLess(elapsed, 0.5)
                self.assertTrue(store.threads[job_id].is_alive())
                self.assertIn(job_id, store.cancel_events)
                self.assertTrue(store.jobs[job_id]["shutdown_incomplete"])

            release.set()
            store.close()

        with store.lock:
            self.assertEqual(store.threads, {})
            self.assertEqual(store.cancel_events, {})
            self.assertEqual(store.jobs, {})

    def test_start_and_close_are_atomic_for_thread_registration_and_start(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4)
        original_start = threading.Thread.start
        start_entered = threading.Event()
        allow_start = threading.Event()
        errors: list[BaseException] = []

        def delayed_start(thread: threading.Thread) -> None:
            start_entered.set()
            allow_start.wait(timeout=1)
            original_start(thread)

        def start_job() -> None:
            try:
                _start_job_payload("folder=.", default_folder=None, store=store)
            except BaseException as exc:  # noqa: BLE001 - the test records failures from the racing thread.
                errors.append(exc)

        def close_store() -> None:
            try:
                store.close()
            except BaseException as exc:  # noqa: BLE001 - the test records failures from the racing thread.
                errors.append(exc)

        with patch.object(threading.Thread, "start", delayed_start), patch(
            "deepfake_lens.webapp_jobs._scan_payload",
            return_value={"summary": {"total": 0}, "items": []},
        ):
            starter = threading.Thread(target=start_job)
            original_start(starter)
            self.assertTrue(start_entered.wait(timeout=1))
            closer = threading.Thread(target=close_store)
            original_start(closer)
            allow_start.set()
            starter.join(timeout=1)
            closer.join(timeout=1)

        self.assertEqual(errors, [])

    def test_worker_exception_transitions_to_failed_terminal_state(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4)
        job: dict[str, object] = {}
        with patch("deepfake_lens.webapp_jobs._scan_payload", side_effect=RuntimeError("injected failure")):
            started = _start_job_payload("folder=.", default_folder=None, store=store)
            job_id = str(started["job_id"])
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with store.lock:
                    job = dict(store.jobs.get(job_id, {}))
                if job.get("status") == "failed":
                    break
                time.sleep(0.01)

        self.assertEqual(job["status"], "failed")
        result = job.get("result")
        self.assertIsInstance(result, dict)
        assert isinstance(result, dict)
        self.assertEqual(result["error"], "scan_job_failed")
        store.close()

    def test_closing_job_store_purges_retained_local_results(self) -> None:
        store = LocalJobStore(max_active_jobs=1, max_retained_jobs=4)
        with store.lock:
            store.jobs["complete"] = {
                "id": "complete",
                "status": "complete",
                "result": {"path": "/local/evidence"},
            }

        store.close()

        with store.lock:
            self.assertEqual(store.jobs, {})
        self.assertTrue(store.closed)

    def test_cancel_does_not_mutate_complete_job(self) -> None:
        store = LocalJobStore()
        with store.lock:
            store.jobs["x"] = {
                "id": "x",
                "status": "complete",
                "cancel_requested": False,
            }

        payload = _cancel_job_payload("id=x", store=store)

        self.assertEqual(payload["status"], "complete")
        self.assertFalse(payload["cancel_requested"])


if __name__ == "__main__":
    unittest.main()
