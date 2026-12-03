"""Application identity, resource lookup and data folder paths.

Source runs and frozen runs both go through here, so no build machine path ends up in the app."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "Shelby Recovery Tool"
APP_VERSION = "2.2"
APP_EXE_NAME = "Shelby_Recovery_Tool_v2.2.exe"
APP_ORGANIZATION = "Shelby"
APP_DATA_NAME = "ShelbyRecoveryTool"
LEGACY_DATA_NAME = "ShelbyFlashTool"

TOOL_NAMES = ("adb.exe", "fastboot.exe", "antumbra.exe")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Directory that contains the executable (or the project root in source mode)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """Directory holding bundled read-only resources (handles one-file extraction)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return app_dir()


def _env_dir(name: str, fallback: str) -> Path:
    value = os.environ.get(name)
    if value and Path(value).is_dir():
        return Path(value)
    return Path.home() / fallback


def _portable_dir() -> Path | None:
    """A writable ``data`` folder beside a frozen executable, else ``None``.

    This is what makes the one-file build portable: settings, logs and the
    self-test report travel with the EXE.  When the folder cannot be written
    (Program Files, read-only media) the per-user APPDATA location is used.
    """
    if not is_frozen():
        return None
    base = app_dir() / "data"
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".write-probe"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
    except OSError:
        return None
    return base


def data_dir() -> Path:
    """Writable directory for settings, logs and history.

    Order: ``SHELBY_DATA_DIR`` -> ``<exe folder>\\data`` (portable) ->
    ``%APPDATA%\\ShelbyRecoveryTool`` -> ``%TEMP%\\ShelbyRecoveryTool``.
    A profile written by Shelby Flash Tool 2.1 is copied across on first run.
    """
    override = os.environ.get("SHELBY_DATA_DIR")
    if override:
        try:
            path = Path(override).expanduser()
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            pass

    portable = _portable_dir()
    if portable is not None:
        return portable

    base = _env_dir("APPDATA", "AppData/Roaming")
    _migrate_legacy_profile(base)
    path = base / APP_DATA_NAME
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = Path(os.environ.get("TEMP", ".")) / APP_DATA_NAME
        path.mkdir(parents=True, exist_ok=True)
    return path


def _migrate_legacy_profile(base: Path) -> None:
    """Carry settings, history and logs over from the 2.1 profile once."""
    target = base / APP_DATA_NAME
    if target.exists():
        return
    legacy = base / LEGACY_DATA_NAME
    if not legacy.is_dir():
        return
    try:
        shutil.copytree(legacy, target)
    except OSError:
        pass


def config_dir() -> Path:
    path = data_dir() / "config"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _search_dirs(directory: Path | None) -> list[Path]:
    if directory is None:
        return []
    result = [directory]
    for sub in ("platform-tools", "tools", "bin"):
        result.append(directory / sub)
    return result


def find_tool(name: str, override: str | Path | None = None) -> tuple[Path | None, str]:
    """Locate a bundled or installed executable.

    Returns ``(path, source)`` where source is a short human readable origin:
    ``"custom"``, ``"app"``, ``"bundled"``, ``"path"`` or ``"missing"``.
    """
    # 1. An explicit file path or an explicit platform-tools directory.
    direct: list[tuple[Path, str]] = []
    if override:
        raw = Path(str(override)).expanduser()
        if raw.is_file():
            direct.append((raw, "custom"))
        elif raw.is_dir():
            direct.extend((directory / name, "custom") for directory in _search_dirs(raw))

    # 2. Files placed next to the EXE (lets users override bundled tools).
    direct.extend((directory / name, "app") for directory in _search_dirs(app_dir()))

    # 3. Read-only resources extracted by the one-file bundle.
    direct.extend((directory / name, "bundled") for directory in _search_dirs(resource_dir()))

    seen: set[str] = set()
    for candidate, source in direct:
        key = os.path.normcase(str(candidate))
        if key in seen:
            continue
        seen.add(key)
        try:
            if candidate.is_file():
                return candidate.resolve(), source
        except OSError:
            continue

    found = shutil.which(name)
    if found:
        return Path(found), "path"
    return None, "missing"


def da_library_dir() -> Path:
    """Bundled collection of MediaTek Download Agent files."""
    candidates = [resource_dir() / "tools" / "da", app_dir() / "tools" / "da"]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[-1]


def supported_image_filter() -> str:
    return "Disk images (*.img *.bin);;All files (*.*)"
