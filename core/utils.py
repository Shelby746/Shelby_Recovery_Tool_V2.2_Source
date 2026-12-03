"""Small shared helpers that do not belong to a single subsystem."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def mask_serial(serial: str) -> str:
    if not serial:
        return "-"
    if len(serial) <= 6:
        return serial[:2] + "•" * max(2, len(serial) - 2)
    return f"{serial[:4]}••••{serial[-4:]}"


def human_when(iso_text: str) -> str:
    if not iso_text:
        return "-"
    try:
        moment = datetime.strptime(iso_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso_text
    delta = datetime.now() - moment
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 86400 * 7:
        return f"{seconds // 86400} d ago"
    return moment.strftime("%Y-%m-%d %H:%M")


def safe_filename(text: str, fallback: str = "operation") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return cleaned or fallback


def open_path(path: str | Path) -> bool:
    target = str(path)
    try:
        if not Path(target).exists():
            return False
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
        return True
    except OSError:
        return False


def reveal_in_explorer(path: str | Path) -> bool:
    target = Path(path)
    try:
        if not target.exists():
            return False
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            return open_path(target.parent)
        return True
    except OSError:
        return False


def human_bytes(size: int | float | None) -> str:
    if size is None:
        return "-"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def shorten_path(path: str | Path, limit: int = 62) -> str:
    text = str(path)
    if len(text) <= limit:
        return text
    return "…" + text[-(limit - 1):]
