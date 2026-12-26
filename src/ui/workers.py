"""Background QThread worker for non-blocking analysis, auto-edit, preview, and export."""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class TaskWorker(QThread):
    """Runs a long-running local task on a worker thread with progress & cancellation signals."""

    progress = Signal(str, float)
    log = Signal(str)
    finishedResult = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        fn: Callable[..., Any],
        cancel_event: threading.Event,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._fn = fn
        self._cancel_event = cancel_event

    def run(self) -> None:
        try:
            result = self._fn(
                progress_cb=lambda msg, frac: self.progress.emit(str(msg), float(frac)),
                log_cb=lambda msg: self.log.emit(str(msg)),
                cancel_event=self._cancel_event,
            )
            if self._cancel_event.is_set():
                self.failed.emit("Cancelled by user.")
            else:
                self.finishedResult.emit(result)
        except Exception as exc:
            if self._cancel_event.is_set():
                self.failed.emit("Cancelled by user.")
            else:
                tb = traceback.format_exc()
                self.log.emit(tb)
                self.failed.emit(str(exc))
