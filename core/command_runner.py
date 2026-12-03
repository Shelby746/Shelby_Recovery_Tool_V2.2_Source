"""Run a command and capture stdout, stderr, exit code and timing.

Background tasks use this; the UI never calls it directly."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
DEFAULT_TIMEOUT = 180.0

LineCallback = Callable[[str, str], None]  # (stream, text) with stream in {"out", "err"}


def quote_command(args: Sequence[str | Path]) -> str:
    return subprocess.list2cmdline([str(a) for a in args])


def resolve_executable(program: str | Path) -> Path | None:
    """Resolve ``program`` to a real file without trusting the shell."""
    raw = Path(str(program))
    if raw.is_file():
        return raw
    if raw.parent != Path(".") or os.sep in str(program) or "/" in str(program):
        return None
    found = shutil.which(str(program))
    return Path(found) if found else None


@dataclass
class CommandResult:
    args: list[str] = field(default_factory=list)
    returncode: int = -1
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False
    cancelled: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out and not self.cancelled and not self.error

    @property
    def combined_output(self) -> str:
        parts = [part for part in (self.stdout, self.stderr) if part]
        return "\n".join(part.rstrip() for part in parts)

    @property
    def summary(self) -> str:
        if self.error:
            return self.error
        if self.cancelled:
            return "Cancelled"
        if self.timed_out:
            return "Timed out"
        return f"Exit code {self.returncode}"


def _kill_tree(pid: int) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                creationflags=CREATE_NO_WINDOW,
                timeout=15,
            )
        else:
            os.kill(pid, 9)
    except Exception:
        pass


def run_command(
    args: Sequence[str | Path],
    *,
    cwd: str | Path | None = None,
    timeout: float | None = DEFAULT_TIMEOUT,
    cancel_event: threading.Event | None = None,
    on_line: LineCallback | None = None,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    encoding: str = "utf-8",
) -> CommandResult:
    """Run a command and capture stdout, stderr, exit code and timing.

    stdout and stderr are captured separately; ``on_line`` receives each line
    as soon as it is produced so long-running commands can stream into the UI.
    Cancellation kills the whole process tree on Windows.
    """
    arg_list = [str(a) for a in args]
    result = CommandResult(args=arg_list)
    if not arg_list:
        result.error = "No command supplied."
        return result

    executable = resolve_executable(arg_list[0])
    if executable is None:
        result.error = f"Executable not found: {arg_list[0]}"
        result.returncode = 127
        return result
    executable_args = [str(executable), *arg_list[1:]]

    run_env = os.environ.copy()
    # Python-based engines buffer stdout when piped; unbuffered keeps the log live.
    run_env.setdefault("PYTHONUNBUFFERED", "1")
    run_env.setdefault("PYTHONIOENCODING", "utf-8")
    if env:
        run_env.update(env)

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    lock = threading.Lock()

    def reader(stream, kind: str) -> None:
        try:
            for raw in iter(stream.readline, b""):
                if not raw:
                    break
                text = raw.decode(encoding, errors="replace").rstrip("\r\n")
                with lock:
                    (stdout_parts if kind == "out" else stderr_parts).append(text)
                if on_line:
                    try:
                        on_line(kind, text)
                    except Exception:
                        pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    started = time.monotonic()
    creationflags = CREATE_NO_WINDOW
    startupinfo = None
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0  # SW_HIDE

    try:
        process = subprocess.Popen(
            executable_args,
            cwd=str(cwd) if cwd else None,
            stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=run_env,
            creationflags=creationflags,
            startupinfo=startupinfo,
        )
    except OSError as exc:
        result.error = f"Could not start {Path(executable).name}: {exc}"
        result.returncode = 126
        result.duration = time.monotonic() - started
        return result

    out_thread = threading.Thread(target=reader, args=(process.stdout, "out"), daemon=True)
    err_thread = threading.Thread(target=reader, args=(process.stderr, "err"), daemon=True)
    out_thread.start()
    err_thread.start()

    if input_text is not None and process.stdin is not None:
        try:
            process.stdin.write(input_text.encode(encoding, errors="replace"))
            process.stdin.close()
        except OSError:
            pass

    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                result.cancelled = True
                _kill_tree(process.pid)
                break
            if timeout is not None and (time.monotonic() - started) > timeout:
                result.timed_out = True
                _kill_tree(process.pid)
                break
            if process.poll() is not None:
                break
            time.sleep(0.05)
    finally:
        try:
            code = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _kill_tree(process.pid)
            try:
                code = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                code = -1
        out_thread.join(timeout=5)
        err_thread.join(timeout=5)

    result.returncode = code
    result.duration = time.monotonic() - started
    with lock:
        result.stdout = "\n".join(stdout_parts)
        result.stderr = "\n".join(stderr_parts)
    if result.cancelled:
        result.error = "Operation cancelled."
    elif result.timed_out:
        result.error = f"Timed out after {timeout:.0f} seconds."
    return result


def tool_version(exe: str | Path, args: Iterable[str] = ("--version",), timeout: float = 12.0) -> str:
    """Best-effort version string for the dependency panel."""
    result = run_command([str(exe), *args], timeout=timeout)
    text = (result.stdout or result.stderr).strip().splitlines()
    return text[0].strip() if text else ""
