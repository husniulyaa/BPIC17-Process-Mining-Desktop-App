"""Centralized background task load-balancer to prevent GIL contention & OOM crashes.

Designed to stay smooth on mainstream 4-core / 8 GB RAM laptops (e.g. Intel Core
i5 Gen 10) even when loading large event logs (BPIC17 1.2M events) or running
Tahap 2 Petri net discovery & evaluation:
- Caps native BLAS/OpenMP thread pools so at least half the CPU remains free for Qt.
- Serializes heavy Pandas/PM4Py tasks through a single ``LowPriority`` worker
  thread with LIFO priority so whichever tab the user is actively viewing runs
  first without competing for the Python GIL or spiking RAM.
- Yields briefly between queued jobs and triggers ``gc.collect()`` after each
  heavy job so the Qt UI event loop repaints smoothly and reclaims RAM promptly.
- Supports live progress stage callbacks and clean shutdown on window close.
"""

from __future__ import annotations

from collections import OrderedDict
import gc
import os
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, QTimer, Signal


def configure_low_end_cpu_guard() -> int:
    """Limit OpenMP/BLAS worker threads to avoid 100% CPU starvation on 4-core CPUs."""
    logical_cores = os.cpu_count() or 2
    safe_threads = max(1, min(2, logical_cores // 2))
    val = str(safe_threads)
    for env_var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ.setdefault(env_var, val)
    return safe_threads


configure_low_end_cpu_guard()


class _RunnerThread(QThread):
    task_succeeded = Signal(str, int, object)
    task_failed = Signal(str, int, str)
    stage_changed = Signal(str, int, str)

    def __init__(
        self,
        key: str,
        generation: int,
        fn: Callable[..., Any],
        *,
        accepts_stage_cb: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.generation = generation
        self._fn = fn
        self._accepts_stage_cb = accepts_stage_cb

    def run(self) -> None:
        try:
            if self._accepts_stage_cb:
                result = self._fn(
                    lambda msg: self.stage_changed.emit(self.key, self.generation, str(msg))
                )
            else:
                result = self._fn()
            self.task_succeeded.emit(self.key, self.generation, result)
        except Exception as exc:  # noqa: BLE001
            self.task_failed.emit(self.key, self.generation, str(exc))


class TaskScheduler(QObject):
    """Single-concurrency LIFO priority scheduler for heavy DataFrame & PM4Py tasks."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._generation: int = 0
        self._shutting_down: bool = False
        self._queue: OrderedDict[
            str,
            tuple[
                int,
                Callable[..., Any],
                Callable[[Any], None],
                Callable[[str], None],
                Callable[[str], None] | None,
                bool,
            ],
        ] = OrderedDict()
        self._active_runner: _RunnerThread | None = None
        self._callbacks: tuple[
            Callable[[Any], None],
            Callable[[str], None],
            Callable[[str], None] | None,
        ] | None = None

    @property
    def generation(self) -> int:
        return self._generation

    def is_busy(self) -> bool:
        return self._active_runner is not None and self._active_runner.isRunning()

    def reset_generation(self) -> int:
        """Invalidate all pending/in-flight tasks when a new dataset is loaded."""
        self._shutting_down = False
        self._generation += 1
        self._queue.clear()
        gc.collect()
        return self._generation

    def shutdown(self, timeout_ms: int = 2500) -> None:
        """Stop dispatching new jobs and wait briefly for any running worker."""
        self._shutting_down = True
        self._generation += 1
        self._queue.clear()
        runner = self._active_runner
        if runner is not None and runner.isRunning():
            runner.wait(max(200, int(timeout_ms)))

    def submit(
        self,
        key: str,
        fn: Callable[..., Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[str], None],
        *,
        high_priority: bool = True,
        on_stage: Callable[[str], None] | None = None,
        accepts_stage_cb: bool = False,
    ) -> None:
        """Schedule ``fn`` under ``key``, replacing any older queued task for ``key``."""
        if self._shutting_down:
            return
        if key in self._queue:
            del self._queue[key]
        self._queue[key] = (
            self._generation,
            fn,
            on_success,
            on_error,
            on_stage,
            accepts_stage_cb,
        )
        if high_priority:
            # Move to end; we pop from end (LIFO) so the user's active tab runs next!
            self._queue.move_to_end(key, last=True)
        self._pump()

    def _pump(self) -> None:
        if self._shutting_down or self._active_runner is not None or not self._queue:
            return

        key, (gen, fn, on_success, on_error, on_stage, accepts_stage_cb) = (
            self._queue.popitem(last=True)
        )
        if gen != self._generation:
            self._pump()
            return

        runner = _RunnerThread(
            key,
            gen,
            fn,
            accepts_stage_cb=accepts_stage_cb,
            parent=self,
        )
        self._callbacks = (on_success, on_error, on_stage)
        runner.task_succeeded.connect(self._on_succeeded)
        runner.task_failed.connect(self._on_failed)
        runner.stage_changed.connect(self._on_stage)
        runner.finished.connect(self._on_finished)
        runner.finished.connect(runner.deleteLater)
        self._active_runner = runner
        # LowPriority guarantees the OS prioritizes Qt GUI painting & input events
        runner.start(QThread.Priority.LowPriority)

    def _on_stage(self, _key: str, gen: int, message: str) -> None:
        if gen == self._generation and self._callbacks is not None:
            _, _, on_stage = self._callbacks
            if on_stage is not None:
                on_stage(message)

    def _on_succeeded(self, _key: str, gen: int, result: Any) -> None:
        if gen == self._generation and self._callbacks is not None:
            on_success, _, _ = self._callbacks
            on_success(result)

    def _on_failed(self, _key: str, gen: int, message: str) -> None:
        if gen == self._generation and self._callbacks is not None:
            _, on_error, _ = self._callbacks
            on_error(message)

    def _on_finished(self) -> None:
        self._active_runner = None
        self._callbacks = None
        gc.collect()
        if not self._shutting_down and self._queue:
            # Brief 25ms UI breath so Qt repaints smoothly between heavy queued tasks
            QTimer.singleShot(25, self._pump)


GLOBAL_TASK_SCHEDULER = TaskScheduler()

__all__ = [
    "GLOBAL_TASK_SCHEDULER",
    "TaskScheduler",
    "configure_low_end_cpu_guard",
]
