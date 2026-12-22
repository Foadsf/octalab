# SPDX-License-Identifier: GPL-3.0-or-later
"""Non-blocking PyQt6 bridge wrapping OctaveKernel on a dedicated FIFO worker thread."""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable

from PyQt6.QtCore import QObject, pyqtSignal

from octalab.kernel import ExecutionResult, OctaveKernel


class QtOctaveBridge(QObject):
    """Runs OctaveKernel jobs off the Qt GUI thread and emits typed signals."""

    ready = pyqtSignal(str)
    startup_failed = pyqtSignal(str)
    busy_changed = pyqtSignal(bool)
    output_received = pyqtSignal(str, bool)
    workspace_updated = pyqtSignal(list)
    cwd_changed = pyqtSignal(str)
    figures_updated = pyqtSignal(list)
    ui_event = pyqtSignal(str, dict)
    command_finished = pyqtSignal(object)
    variable_ready = pyqtSignal(str, dict)
    packages_ready = pyqtSignal(list)
    completions_ready = pyqtSignal(str, list)

    def __init__(self, kernel: OctaveKernel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.kernel = kernel
        self.kernel.on_output = lambda text, is_err: self.output_received.emit(text, is_err)
        self.kernel.on_event = lambda kind, payload: self.ui_event.emit(kind, payload)
        self._jobs: queue.Queue[tuple[str, Any] | None] = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker_loop, daemon=True, name="octalab-qt-bridge"
        )
        self._started = False

    def start(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()
        self._jobs.put(("boot", None))

    def shutdown(self) -> None:
        self._jobs.put(None)
        self.kernel.stop()

    def execute_async(
        self,
        code: str,
        *,
        echo: bool = False,
        background: bool = False,
        callback: Callable[[ExecutionResult], None] | None = None,
    ) -> None:
        self._jobs.put(("exec", (code, background, callback)))

    def fetch_variable_async(self, name: str) -> None:
        self._jobs.put(("var", name))

    def list_packages_async(self) -> None:
        self._jobs.put(("pkgs", None))

    def complete_async(self, prefix: str) -> None:
        self._jobs.put(("complete", prefix))

    def interrupt(self) -> None:
        self.kernel.interrupt()

    def restart_async(self) -> None:
        self._jobs.put(("restart", None))

    def _worker_loop(self) -> None:
        while True:
            item = self._jobs.get()
            if item is None:
                break
            kind, payload = item
            try:
                if kind == "boot":
                    self.busy_changed.emit(True)
                    try:
                        self.kernel.start()
                        self.cwd_changed.emit(self.kernel.cwd)
                        self.ready.emit(self.kernel.install.version_str)
                    except Exception as exc:
                        self.startup_failed.emit(str(exc))
                    finally:
                        self.busy_changed.emit(False)
                elif kind == "restart":
                    self.busy_changed.emit(True)
                    try:
                        self.kernel.restart()
                        self.workspace_updated.emit([])
                        self.cwd_changed.emit(self.kernel.cwd)
                        self.ready.emit(self.kernel.install.version_str)
                    except Exception as exc:
                        self.startup_failed.emit(str(exc))
                    finally:
                        self.busy_changed.emit(False)
                elif kind == "exec":
                    code, background, cb = payload
                    self.busy_changed.emit(True)
                    try:
                        res = self.kernel.execute(code)
                        self.cwd_changed.emit(res.cwd)
                        if res.workspace is not None:
                            self.workspace_updated.emit(res.workspace)
                        if res.figures:
                            self.figures_updated.emit([{**f, "background": background} for f in res.figures])
                        self.command_finished.emit(res)
                        if cb:
                            cb(res)
                    finally:
                        self.busy_changed.emit(False)
                elif kind == "var":
                    data = self.kernel.fetch_variable(payload)
                    self.variable_ready.emit(payload, data)
                elif kind == "pkgs":
                    pkgs = self.kernel.list_packages()
                    self.packages_ready.emit(pkgs)
                elif kind == "complete":
                    matches = self.kernel.list_completions(payload)
                    self.completions_ready.emit(payload, matches)
            except Exception as exc:
                self.output_received.emit(f"OctaLab bridge error: {exc}\n", True)
                self.busy_changed.emit(False)
