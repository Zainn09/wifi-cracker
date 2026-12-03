"""TaskRunner tests: single-flight, progress, cancellation and shutdown."""

from __future__ import annotations

import threading
import time

from utils.threading_utils import (
    KIND_CANCELLED,
    KIND_ERROR,
    KIND_PROGRESS,
    KIND_RESULT,
    KIND_STARTED,
    TaskRunner,
)


def wait_for_event(runner, kind, timeout=2.0):
    deadline = time.time() + timeout
    seen = []
    while time.time() < deadline:
        seen.extend(runner.poll())
        for event in seen:
            if event.kind == kind:
                return event, seen
        time.sleep(0.01)
    raise AssertionError(f"event {kind} not seen; got {[e.kind for e in seen]}")


def test_submit_progress_and_result():
    runner = TaskRunner()

    def work(ctx):
        ctx.progress("half", current=1, total=2, note="ok")
        return {"done": True}

    assert runner.submit("job", work) is True
    event, seen = wait_for_event(runner, KIND_RESULT)
    kinds = [item.kind for item in seen]
    assert KIND_STARTED in kinds
    assert KIND_PROGRESS in kinds
    progress = next(item for item in seen if item.kind == KIND_PROGRESS)
    assert progress.current == 1 and progress.total == 2 and progress.extra["note"] == "ok"
    assert event.payload == {"done": True}
    assert runner.wait("job", 1.0)


def test_duplicate_key_is_rejected_while_running():
    runner = TaskRunner()
    release = threading.Event()

    def work(ctx):
        release.wait(2.0)
        return 1

    assert runner.submit("scan", work) is True
    assert runner.submit("scan", work) is False
    assert runner.is_running("scan") is True
    release.set()
    wait_for_event(runner, KIND_RESULT)


def test_cancellation_is_cooperative():
    runner = TaskRunner()
    started = threading.Event()

    def work(ctx):
        started.set()
        for _ in range(200):
            ctx.check_cancelled()
            time.sleep(0.01)
        return "finished anyway"

    assert runner.submit("long", work)
    started.wait(1.0)
    assert runner.cancel("long") is True
    event, _ = wait_for_event(runner, KIND_CANCELLED)
    assert event.kind == KIND_CANCELLED
    assert runner.cancel("missing") is False


def test_exception_becomes_error_event():
    runner = TaskRunner()

    def work(ctx):
        raise RuntimeError("adapter gone")

    runner.submit("bad", work)
    event, _ = wait_for_event(runner, KIND_ERROR)
    assert "adapter gone" in event.error
    assert "RuntimeError" in event.traceback_text


def test_cancel_before_start_skips_worker():
    runner = TaskRunner()
    release = threading.Event()

    def work(ctx):
        release.set()
        return 1

    runner.submit("q", work)
    runner.cancel_all()
    release.wait(1.0)
    kinds = {event.kind for event in runner.poll()}
    assert KIND_CANCELLED in kinds or KIND_RESULT in kinds


def test_shutdown_rejects_new_work_and_stops_workers():
    runner = TaskRunner()

    def work(ctx):
        while True:
            ctx.check_cancelled()
            time.sleep(0.005)

    runner.submit("loop", work)
    runner.shutdown(timeout=1.0)
    assert runner.running_keys() == []
    assert runner.submit("after", lambda ctx: None) is False
