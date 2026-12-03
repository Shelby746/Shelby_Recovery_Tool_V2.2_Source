"""JSON settings with atomic writes.

Settings live in the portable data folder, or in
%APPDATA%\\ShelbyRecoveryTool when the EXE folder is read-only.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Callable

from . import paths

SETTINGS_FILE = "settings.json"

DEFAULTS: dict[str, Any] = {
    "schema": 4,
    "appearance": {
        "theme": "amoled",
        "accent": "#FFFFFF",
        "custom_themes": [],
        "font_family": "IBM Plex Mono",
        "font_size": 10,
    },
    "paths": {
        "platform_tools_dir": "",
        "antumbra_path": "",
        "da_dir": "",
        "log_dir": "",
    },
    "behaviour": {
        "auto_refresh": True,
        "refresh_interval": 3.0,
        "confirm_destructive": True,
        "ask_log_folder": False,
        "save_screenshots": True,
        "max_console_lines": 6000,
        "auto_open_last_page": False,
        "animations": True,
    },
    "ui": {
        "last_page": "flash",
        "window_geometry": "",
        "window_state": "",
        "console_width": 470,
        "reveal_serial": False,
        "user_name": os.environ.get("USERNAME") or os.environ.get("USER") or "operator",
        "welcome_version": "",
    },
    "brands": {
        "hmd": "",
        "samsung": "",
        "oppo": "",
        "xiaomi": "",
        "honor": "",
        "transsion": "",
    },
    "recent": {
        "vbmeta": "",
        "empty_image": "",
        "system_image": "",
        "boot_image": "",
        "scatter": "",
        "da_file": "",
        "firmware_folder": "",
        "backup_folder": "",
    },
}


def _merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge stored values over defaults, keeping only known keys."""
    result = copy.deepcopy(base)
    for key, value in incoming.items():
        if key not in result:
            continue
        if isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


class Settings:
    """Mutable settings object with change notification."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (paths.config_dir() / SETTINGS_FILE)
        self.values: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self._listeners: list[Callable[[], None]] = []
        self.load()

    # -- persistence -----------------------------------------------------
    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # A corrupt file must not stop the application from starting.
            try:
                self.path.replace(self.path.with_suffix(".corrupt"))
            except OSError:
                pass
            return
        if isinstance(data, dict):
            try:
                previous = int(data.get("schema", 1) or 1)
            except (TypeError, ValueError):
                previous = 1
            self.values = _merge(DEFAULTS, data)
            if previous < 4:
                # The AMOLED workspace is the default. Profiles written by
                # older builds move to it, with the log on the left.
                self.values["schema"] = 4
                self.values["appearance"]["theme"] = "amoled"
                self.values["appearance"]["accent"] = "#FFFFFF"
                self.values["ui"]["console_width"] = 470
                self.values["ui"]["last_page"] = "flash"
                try:
                    self.save()
                except OSError:
                    pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.values, indent=2, ensure_ascii=False)
        fd, temp_name = tempfile.mkstemp(
            prefix="settings-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            try:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
            except OSError:
                pass

    # -- access ----------------------------------------------------------
    def get(self, section: str, key: str | None = None, default: Any = None) -> Any:
        if key is None:
            return self.values.get(section, default)
        return self.values.get(section, {}).get(key, default)

    def set(self, section: str, key: str, value: Any) -> None:
        self.values.setdefault(section, {})[key] = value

    def update(self, section: str, values: dict[str, Any]) -> None:
        self.values.setdefault(section, {}).update(values)

    def reset(self) -> None:
        self.values = copy.deepcopy(DEFAULTS)

    # -- notification ----------------------------------------------------
    def subscribe(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # a broken listener must not break settings
                pass

    # -- resolved values -------------------------------------------------
    @property
    def log_dir(self) -> Path:
        configured = self.get("paths", "log_dir") or ""
        if configured:
            try:
                path = Path(configured)
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                pass
        return paths.default_logs_dir()

    @property
    def da_dir(self) -> Path:
        configured = self.get("paths", "da_dir") or ""
        if configured:
            path = Path(configured)
            if path.is_dir():
                return path
        return paths.da_library_dir()

    def remember_recent(self, key: str, value: str | Path) -> None:
        key = key.strip()
        if key not in DEFAULTS["recent"]:
            return
        self.set("recent", key, str(value))
