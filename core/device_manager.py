"""ADB and Fastboot polling.

One thread checks both transports and refreshes getprop now and then. Polling pauses while a flash is running."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from . import adb as adb_mod
from . import fastboot as fastboot_mod
from . import paths
from .command_runner import run_command
from .settings import Settings


@dataclass
class DeviceSnapshot:
    adb_devices: list[adb_mod.AdbDevice] = field(default_factory=list)
    fastboot_devices: list[fastboot_mod.FastbootDevice] = field(default_factory=list)
    props: dict[str, dict[str, str]] = field(default_factory=dict)
    adb_path: Path | None = None
    fastboot_path: Path | None = None
    antumbra_path: Path | None = None
    adb_source: str = "missing"
    fastboot_source: str = "missing"
    antumbra_source: str = "missing"
    errors: list[str] = field(default_factory=list)
    scanned_at: datetime = field(default_factory=datetime.now)

    @property
    def adb_available(self) -> bool:
        return self.adb_path is not None

    @property
    def fastboot_available(self) -> bool:
        return self.fastboot_path is not None

    @property
    def antumbra_available(self) -> bool:
        return self.antumbra_path is not None

    def adb_device(self, serial: str | None = None) -> adb_mod.AdbDevice | None:
        return adb_mod.pick_device(self.adb_devices, serial)

    def fastboot_device(self, serial: str | None = None) -> fastboot_mod.FastbootDevice | None:
        if not self.fastboot_devices:
            return None
        if serial:
            for device in self.fastboot_devices:
                if device.serial == serial:
                    return device
        return self.fastboot_devices[0]

    def props_for(self, serial: str | None) -> dict[str, str]:
        if serial:
            return self.props.get(serial, {})
        if self.adb_devices:
            return self.props.get(self.adb_devices[0].serial, {})
        return {}

    @property
    def connected(self) -> bool:
        return bool(self.adb_devices or self.fastboot_devices)


class DeviceManager(QThread):
    snapshot = Signal(object)

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._stop = threading.Event()
        self._busy = threading.Event()
        self._wake = threading.Event()
        self._last_props: dict[str, float] = {}
        self._props_cache: dict[str, dict[str, str]] = {}
        self.last_snapshot = DeviceSnapshot()

    # -- control ---------------------------------------------------------
    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def refresh_now(self) -> None:
        self._wake.set()

    def set_busy(self, busy: bool) -> None:
        if busy:
            self._busy.set()
        else:
            self._busy.clear()
            self.refresh_now()

    @property
    def busy(self) -> bool:
        return self._busy.is_set()

    # -- thread loop -----------------------------------------------------
    def run(self) -> None:
        self._emit_scan(initial=True)
        while not self._stop.is_set():
            interval = float(self.settings.get("behaviour", "refresh_interval", 3.0) or 3.0)
            if not self.settings.get("behaviour", "auto_refresh", True):
                interval = max(interval, 5.0)
            self._sleep(interval)
            if self._stop.is_set():
                break
            if self._busy.is_set():
                continue
            self._emit_scan()

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self._stop.is_set():
            if self._wake.wait(0.15):
                self._wake.clear()
                return
            if time.monotonic() >= end:
                return

    def _emit_scan(self, initial: bool = False) -> None:
        try:
            snapshot = self._scan(initial=initial)
        except Exception as exc:  # never let the poller die
            snapshot = DeviceSnapshot(errors=[f"Device scan failed: {exc}"])
        self.last_snapshot = snapshot
        self.snapshot.emit(snapshot)

    # -- scanning --------------------------------------------------------
    def _scan(self, initial: bool = False) -> DeviceSnapshot:
        settings = self.settings
        adb_path, adb_source = paths.find_tool(
            "adb.exe", settings.get("paths", "platform_tools_dir") or None
        )
        fb_path, fb_source = paths.find_tool(
            "fastboot.exe", settings.get("paths", "platform_tools_dir") or None
        )
        tool_path, tool_source = paths.find_tool(
            "antumbra.exe", settings.get("paths", "antumbra_path") or None
        )

        snapshot = DeviceSnapshot(
            adb_path=adb_path,
            fastboot_path=fb_path,
            antumbra_path=tool_path,
            adb_source=adb_source,
            fastboot_source=fb_source,
            antumbra_source=tool_source,
        )

        if adb_path:
            result = run_command([str(adb_path), "devices", "-l"], timeout=12)
            if result.error:
                snapshot.errors.append(result.error)
            else:
                snapshot.adb_devices = adb_mod.parse_adb_devices(
                    result.combined_output
                )
                # adb writes daemon startup notices to stderr; only treat a
                # non-zero exit as a real failure when no device was parsed.
                if not result.ok and not snapshot.adb_devices:
                    snapshot.errors.append(
                        (result.stderr or result.stdout or "adb devices failed").strip()
                    )
        else:
            snapshot.errors.append("adb.exe not found.")

        if fb_path:
            result = run_command([str(fb_path), "devices"], timeout=12)
            if result.error:
                snapshot.errors.append(result.error)
            else:
                snapshot.fastboot_devices = fastboot_mod.parse_fastboot_devices(
                    result.combined_output
                )
                if not result.ok and not snapshot.fastboot_devices:
                    snapshot.errors.append(
                        (result.stderr or result.stdout or "fastboot devices failed").strip()
                    )
        else:
            snapshot.errors.append("fastboot.exe not found.")

        snapshot.props = dict(self._props_cache)
        if adb_path and not self._busy.is_set():
            self._refresh_props(adb_path, snapshot)
        return snapshot

    def _refresh_props(self, adb_path: Path, snapshot: DeviceSnapshot) -> None:
        now = time.monotonic()
        for device in snapshot.adb_devices:
            if not device.authorized:
                continue
            last = self._last_props.get(device.serial, 0.0)
            if now - last < 20.0:
                continue
            result = run_command(
                [str(adb_path), "-s", device.serial, "shell", "getprop"],
                timeout=12,
            )
            if result.ok:
                self._props_cache[device.serial] = adb_mod.parse_getprop(result.stdout)
                self._last_props[device.serial] = now
        # Drop cache entries for devices that are gone.
        present = {device.serial for device in snapshot.adb_devices}
        for serial in list(self._props_cache):
            if serial not in present:
                self._props_cache.pop(serial, None)
                self._last_props.pop(serial, None)
        snapshot.props = dict(self._props_cache)

    def props_age(self, serial: str) -> float:
        return time.monotonic() - self._last_props.get(serial, 0.0)
