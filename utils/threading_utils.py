"""Cooperative background tasks with a single queue for UI consumption.

The GUI thread never runs blocking operations: it submits a callable, then drains
`TaskRunner.poll()` from its Tk `after` loop. One worker per key prevents duplicate
scans or exports.
"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from queue import Empty, Queue
from typing import Any

KIND_STARTED = "started"
KIND_PROGRESS = "progress"
KIND_RESULT = "result"
KIND_ERROR = "error"
KIND_CANCELLED = "cancelled"


class TaskCancelled(Exception):
    """Raised by a worker when cooperative cancellation was requested."""


@dataclass
class TaskEvent:
    key: str
    kind: str
    message: str = ""
    current: int | None = None
    total: int | None = None
    payload: Any = None
    error: str = ""
    traceback_text: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class TaskContext:
    def __init__(self, key: str, cancel_event: threading.Event, sink: Queue[TaskEvent]) -> None:
        self.key = key
        self._cancel = cancel_event
        self._sink = sink
        self._cancelled_reported = False

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check_cancelled(self) -> None:
        if self._cancel.is_set():
            raise TaskCancelled()

    def progress(
        self,
        message: str = "",
        *,
        current: int | None = None,
        total: int | None = None,
        **extra: Any,
    ) -> None:
        if self._cancel.is_set():
            raise TaskCancelled()
        self._sink.put(
            TaskEvent(
                key=self.key,
                kind=KIND_PROGRESS,
                message=message,
                current=current,
                total=total,
                extra=extra,
            )
        )


Worker = Callable[[TaskContext], Any]


class TaskRunner:
    def __init__(self) -> None:
        self._events: Queue[TaskEvent] = Queue()
        self._lock = threading.RLock()
        self._workers: dict[str, tuple[threading.Thread, TaskContext]] = {}
        self._closed = False

    # ------------------------------------------------------------------ public
    def submit(self, key: str, worker: Worker) -> bool:
        """Start `worker` unless a live worker already owns `key`."""
        with self._lock:
            if self._closed:
                return False
            current = self._workers.get(key)
            if current and current[0].is_alive():
                return False
            cancel_event = threading.Event()
            context = TaskContext(key, cancel_event, self._events)
            thread = threading.Thread(
                target=self._run, args=(key, worker, context), name=f"wifi-task-{key}", daemon=True
            )
            self._workers[key] = (thread, context)
            self._events.put(TaskEvent(key=key, kind=KIND_STARTED))
            thread.start()
            return True

    def cancel(self, key: str) -> bool:
        with self._lock:
            current = self._workers.get(key)
        if not current:
            return False
        current[1]._cancel.set()
        return True

    def cancel_all(self) -> None:
        with self._lock:
            contexts = [context for _thread, context in self._workers.values()]
        for context in contexts:
            context._cancel.set()

    def is_running(self, key: str) -> bool:
        with self._lock:
            current = self._workers.get(key)
        return bool(current and current[0].is_alive() and not current[1].cancelled)

    def running_keys(self) -> list[str]:
        with self._lock:
            return [key for key, (thread, _ctx) in self._workers.items() if thread.is_alive()]

    def poll(self, limit: int = 250) -> list[TaskEvent]:
        items: list[TaskEvent] = []
        for _ in range(limit):
            try:
                items.append(self._events.get_nowait())
            except Empty:
                break
        return items

    def wait(self, key: str, timeout: float | None = None) -> bool:
        with self._lock:
            current = self._workers.get(key)
        if not current:
            return True
        current[0].join(timeout)
        return not current[0].is_alive()

    def shutdown(self, timeout: float = 3.0) -> None:
        with self._lock:
            self._closed = True
        self.cancel_all()
        with self._lock:
            threads = [thread for thread, _ctx in self._workers.values()]
        for thread in threads:
            thread.join(timeout)
        self._workers.clear()

    # ----------------------------------------------------------------- private
    def _run(self, key: str, worker: Worker, context: TaskContext) -> None:
        try:
            context.check_cancelled()
            result = worker(context)
            if context.cancelled:
                self._events.put(TaskEvent(key=key, kind=KIND_CANCELLED, message="Cancelled."))
            else:
                self._events.put(TaskEvent(key=key, kind=KIND_RESULT, payload=result))
        except TaskCancelled:
            self._events.put(TaskEvent(key=key, kind=KIND_CANCELLED, message="Cancelled."))
        except Exception as exc:  # surfaced to the UI with a traceback for the log
            self._events.put(
                TaskEvent(
                    key=key,
                    kind=KIND_ERROR,
                    error=f"{type(exc).__name__}: {exc}",
                    traceback_text=traceback.format_exc(),
                )
            )
        finally:
            with self._lock:
                current = self._workers.get(key)
                if current and current[0] is threading.current_thread():
                    self._workers.pop(key, None)
