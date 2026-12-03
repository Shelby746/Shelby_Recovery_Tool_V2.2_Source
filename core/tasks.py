"""Background task thread and the context object the pages use.

Steps, progress and output are streamed back to the console on the main thread."""

from __future__ import annotations

import re
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

from PySide6.QtCore import QObject, QThread, Signal

from .command_runner import CommandResult, quote_command, run_command
from .logger import OperationRecord, SessionLog, clock_text, now_text


class TaskCancelled(Exception):
    """Raised inside a task after the user presses Cancel."""


class OperationError(Exception):
    """A precondition failed (missing device, missing file, wrong state)."""


class CommandFailed(Exception):
    """Raised when a command exits non-zero and the flow cannot continue."""

    def __init__(self, action: str, result: CommandResult) -> None:
        self.action = action
        self.result = result
        reason = result.error or result.combined_output.strip() or f"exit code {result.returncode}"
        reason = reason.replace("\n", " ")[:300]
        super().__init__(f"{action}: {reason}")


class TaskSignals(QObject):
    line = Signal(str, str)       # kind, text
    command = Signal(str)         # rendered command line
    step = Signal(str)            # human readable current step
    progress = Signal(int, str)   # percent (-1 = busy), label
    completed = Signal(object)    # OperationRecord


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def clean_output(text: str) -> str:
    """Strip ANSI escapes and the binary frames some engines paint progress with."""
    raw = _ANSI.sub("", str(text))
    if not raw.strip():
        return ""
    kept = "".join(
        ch for ch in raw if 32 <= ord(ch) < 127 or ch == "\t" or ord(ch) > 160
    ).rstrip()
    if len(kept.strip()) < max(2, len(raw.strip()) * 0.6):
        return ""
    return kept


class TaskContext:
    """Everything a task needs: logging, command execution and cancellation."""

    def __init__(self, signals: TaskSignals, cancel_event: threading.Event,
                 session_log: SessionLog | None = None,
                 quiet: bool = False, name: str = "") -> None:
        self.signals = signals
        self.cancel_event = cancel_event
        self.session_log = session_log
        self.quiet = quiet
        self.name = name
        self.started = time.monotonic()
        self._watch: Callable[[str], None] | None = None

    def watch(self, callback: Callable[[str], None] | None) -> None:
        """Register a live callback that sees every raw output line."""
        self._watch = callback

    # -- logging ---------------------------------------------------------
    def log(self, text: str, kind: str = "info") -> None:
        for line in str(text).splitlines() or [""]:
            self.signals.line.emit(kind, line)
            if self.session_log:
                self.session_log.append(kind, line)

    def note(self, text: str) -> None:
        self.log(text, "info")

    def warn(self, text: str) -> None:
        self.log(text, "warn")

    def error(self, text: str) -> None:
        self.log(text, "error")

    def ok(self, text: str) -> None:
        self.log(text, "ok")

    def step(self, text: str) -> None:
        self.log(f"=== {text} ===", "step")
        self.signals.step.emit(text)
        self.progress(-1, text)

    def progress(self, percent: int, label: str = "") -> None:
        self.signals.progress.emit(percent, label)

    # -- cancellation ----------------------------------------------------
    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise TaskCancelled()

    def sleep(self, seconds: float) -> None:
        """Cancellable sleep used between polling attempts."""
        end = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < end:
            self.check_cancel()
            time.sleep(min(0.15, max(0.0, end - time.monotonic())))

    # -- commands --------------------------------------------------------
    def command(self, args: Sequence[str | Path]) -> None:
        rendered = quote_command(args)
        if not self.quiet:
            self.signals.command.emit(rendered)
        if self.session_log:
            self.session_log.append("cmd", rendered)

    def run(
        self,
        args: Sequence[str | Path],
        *,
        cwd: str | Path | None = None,
        timeout: float | None = 180.0,
        echo: bool = True,
    ) -> CommandResult:
        self.check_cancel()
        args = [str(a) for a in args]
        if echo:
            self.command(args)
        started = time.monotonic()
        last_output = [started]
        heartbeat_stop = threading.Event()

        def on_line(stream: str, text: str) -> None:
            cleaned = clean_output(text)
            if not cleaned:
                return
            last_output[0] = time.monotonic()
            if self._watch is not None:
                try:
                    self._watch(cleaned)
                except Exception:
                    pass
            self.log(cleaned, "out" if stream == "out" else "err")
            if self.quiet:
                match = re.search(r"(\d{1,3})\s*%", cleaned)
                if match:
                    self.progress(min(100, int(match.group(1))), "")

        def heartbeat() -> None:
            """Prove the operation is alive when the engine is silent."""
            while not heartbeat_stop.wait(5.0):
                if self.cancel_event.is_set():
                    return
                idle = time.monotonic() - last_output[0]
                if idle < 5.0:
                    continue
                total = time.monotonic() - started
                self.log(
                    f"Still running - {total:.0f}s elapsed, no engine output for "
                    f"{idle:.0f}s.",
                    "info",
                )

        beat = threading.Thread(target=heartbeat, daemon=True)
        beat.start()
        try:
            result = run_command(
                args,
                cwd=cwd,
                timeout=timeout,
                cancel_event=self.cancel_event,
                on_line=on_line,
            )
        finally:
            heartbeat_stop.set()
        elapsed = time.monotonic() - started
        if result.cancelled:
            self.warn(f"Command cancelled after {elapsed:.1f}s")
            raise TaskCancelled()
        status = "OK" if result.ok else (result.error or f"exit code {result.returncode}")
        self.log(f"[{status}] {elapsed:.1f}s", "ok" if result.ok else "error")
        return result

    def run_checked(self, args: Sequence[str | Path], *, action: str = "Command",
                    **kwargs) -> CommandResult:
        result = self.run(args, **kwargs)
        if not result.ok:
            raise CommandFailed(action, result)
        return result


class TaskThread(QThread):
    """Runs one operation function and reports a complete record."""

    def __init__(self, name: str, job: Callable[[TaskContext], None],
                 session_log: SessionLog | None = None, parent: QObject | None = None,
                 quiet: bool = False) -> None:
        super().__init__(parent)
        self.name = name
        self.job = job
        self.session_log = session_log
        self.quiet = quiet
        self.signals = TaskSignals()
        self.cancel_event = threading.Event()
        self.record = OperationRecord(name=name, started=now_text())
        self.result = None

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:  # QThread entry point
        started = time.monotonic()
        context = TaskContext(
            self.signals, self.cancel_event, self.session_log, quiet=self.quiet,
            name=self.name,
        )
        try:
            self.result = self.job(context)
            self.record.success = True
        except TaskCancelled:
            self.record.cancelled = True
            self.record.error = "Operation cancelled by the user."
        except OperationError as exc:
            self.record.error = str(exc)
        except CommandFailed as exc:
            self.record.error = str(exc)
        except Exception as exc:  # unexpected bug: keep the traceback in the log
            self.record.error = f"{type(exc).__name__}: {exc}"
            traceback_text = traceback.format_exc()
            for line in traceback_text.splitlines():
                self.signals.line.emit("error", line)
                if self.session_log:
                    self.session_log.append("error", line)
        finally:
            self.record.duration = time.monotonic() - started
            self.record.finished = now_text()
            self.signals.completed.emit(self.record)


def run_stepwise(context: TaskContext, steps: Sequence[tuple[str, Callable[[], None]]]) -> None:
    """Execute ``(label, callable)`` steps with numbering and cancellation."""
    total = len(steps)
    for index, (label, action) in enumerate(steps, start=1):
        context.check_cancel()
        context.step(f"[{index}/{total}] {label}")
        context.progress(int((index - 1) * 100 / max(1, total)), label)
        action()
        context.progress(int(index * 100 / max(1, total)), label)
