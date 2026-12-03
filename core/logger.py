"""Application logging, session logs and operation history."""

from __future__ import annotations

import json
import logging
import logging.handlers
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def clock_text() -> str:
    return datetime.now().strftime("%H:%M:%S")


def format_duration(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    total = int(seconds)
    millis = int(round((seconds - total) * 100))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}.{millis:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}.{millis:02d}s"
    return f"{secs}.{millis:02d}s"


def setup_logging(log_dir: Path) -> Path:
    """Configure stdlib logging for the lifetime of the process."""
    log_dir.mkdir(parents=True, exist_ok=True)
    target = log_dir / "app.log"
    root = logging.getLogger()
    if getattr(root, "_shelby_configured", False):
        return target
    root.setLevel(logging.INFO)
    handler = logging.handlers.RotatingFileHandler(
        target, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root._shelby_configured = True  # type: ignore[attr-defined]
    logging.getLogger(__name__).info("%s %s started", paths.APP_NAME, paths.APP_VERSION)
    return target


class SessionLog:
    """Writes every console line to a per-run text file."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self.path = self.directory / f"session_{datetime.now():%Y%m%d_%H%M%S}.log"
        self._ensure()

    def _ensure(self) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                self.path.write_text(
                    f"# {paths.APP_NAME} v{paths.APP_VERSION} session log\n"
                    f"# started {now_text()}\n\n",
                    encoding="utf-8",
                )
        except OSError:
            pass

    def set_directory(self, directory: Path) -> None:
        self.directory = Path(directory)
        self.path = self.directory / f"session_{datetime.now():%Y%m%d_%H%M%S}.log"
        self._ensure()

    def append(self, kind: str, text: str) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                for line in text.splitlines() or [""]:
                    handle.write(f"[{stamp}] {kind.upper():<5} {line}\n")
        except OSError:
            pass


@dataclass
class OperationRecord:
    name: str
    started: str
    finished: str = ""
    duration: float = 0.0
    success: bool = False
    cancelled: bool = False
    error: str = ""
    details: str = ""
    log_file: str = ""
    screenshots: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OperationRecord":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in data.items() if key in allowed})


def build_summary(record: OperationRecord) -> str:
    width = 78
    line = "=" * width
    result = "SUCCESS" if record.success else ("CANCELLED" if record.cancelled else "FAILED")
    lines = [
        line,
        f"  {paths.APP_NAME.upper()}  -  OPERATION SUMMARY",
        line,
        "",
        f"  Operation   : {record.name}",
        f"  Started     : {record.started}",
        f"  Finished    : {record.finished or now_text()}",
        f"  Elapsed     : {format_duration(record.duration)}",
        f"  Result      : {result}",
    ]
    if record.error:
        lines.append(f"  Error       : {record.error}")
    if record.details:
        lines.append(f"  Details     : {record.details}")
    if record.log_file:
        lines.append(f"  Session log : {record.log_file}")
    lines.extend(["", line, ""])
    return "\n".join(lines)


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


class OperationHistory:
    """Small JSON history used by the dashboard and the log menu."""

    MAX_ENTRIES = 60

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (paths.data_dir() / "history.json")
        self.entries: list[OperationRecord] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, list):
            self.entries = [
                OperationRecord.from_dict(item) for item in raw if isinstance(item, dict)
            ][: self.MAX_ENTRIES]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps([entry.to_dict() for entry in self.entries], indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def add(self, record: OperationRecord) -> None:
        self.entries.insert(0, record)
        del self.entries[self.MAX_ENTRIES:]
        self.save()

    def recent(self, count: int = 6) -> list[OperationRecord]:
        return self.entries[:count]
