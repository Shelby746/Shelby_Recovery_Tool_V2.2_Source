"""Fastboot command construction and GETVAR parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

BOOTLOADER_PREFIX_RE = re.compile(r"^\((?:bootloader|fastbootd|recovery)\)\s*([^:]+):\s*(.*)$")
GETVAR_FAIL_RE = re.compile(
    r"(?:getvar:)?([A-Za-z0-9_.\-]+)\s+FAILED\s*\(remote:\s*'?([^')]*)'?\)|"
    r"FAILED\s*\(remote:\s*'?([^')]*)'?\)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FastbootDevice:
    serial: str
    state: str = "fastboot"

    @property
    def label(self) -> str:
        return f"{self.serial} (fastboot)"


def parse_fastboot_devices(text: str) -> list[FastbootDevice]:
    devices: list[FastbootDevice] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("list of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state.lower() not in {"fastboot", "fastbootd", "sideload", "bootloader"}:
            continue
        devices.append(FastbootDevice(serial=serial, state=state.lower()))
    return devices


@dataclass
class GetvarResult:
    values: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    def value(self, key: str, default: str = "") -> str:
        return self.values.get(key, default)

    @property
    def finished(self) -> bool:
        return "finished" in self.raw.lower() or bool(self.values)

    def display_rows(self) -> list[tuple[str, str, bool]]:
        """Rows for the GETVAR panel: (label, value, supported)."""
        wanted = [
            ("product", "Product"),
            ("serialno", "Serial number"),
            ("current-slot", "Current slot"),
            ("slot-count", "Slot count"),
            ("version-bootloader", "Bootloader version"),
            ("version-baseband", "Baseband version"),
            ("secure", "Secure boot"),
            ("unlocked", "Unlock state"),
            ("hw-revision", "Hardware revision"),
            ("battery-voltage", "Battery voltage"),
            ("max-download-size", "Max download size"),
            ("is-userspace", "Fastbootd"),
        ]
        rows: list[tuple[str, str, bool]] = []
        for key, label in wanted:
            if key in self.values:
                rows.append((label, self.values[key], True))
            elif key in self.failed:
                rows.append((label, f"Not supported ({self.failed[key]})", False))
        extra = [
            (key, value) for key, value in self.values.items()
            if key not in {pair[0] for pair in wanted}
        ]
        for key, value in sorted(extra):
            rows.append((key, value, True))
        return rows


def parse_getvar(text: str) -> GetvarResult:
    """Parse ``fastboot getvar`` output.

    Most devices write the values to stderr; callers should pass combined
    output.  Both ``(bootloader) key: value`` and ``key: value`` forms are
    accepted, and remote failures are recorded per variable.
    """
    result = GetvarResult(raw=text)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = BOOTLOADER_PREFIX_RE.match(line)
        if match:
            key, value = match.group(1).strip(), match.group(2).strip()
            result.values[key] = value
            continue
        lower = line.lower()
        if "failed" in lower:
            fail = GETVAR_FAIL_RE.search(line)
            if fail:
                name = fail.group(1)
                reason = fail.group(2) or fail.group(3) or "failed"
                if name:
                    result.failed[name] = reason
            continue
        if lower.startswith("finished.") or lower.startswith("sending") or lower.startswith("writing"):
            continue
        if ":" in line and not line.startswith("("):
            key, value = line.split(":", 1)
            key = key.strip()
            if key and " " not in key and len(key) < 48:
                result.values.setdefault(key, value.strip())
    return result


def parse_getvar_value(text: str, key: str) -> str:
    return parse_getvar(text).value(key)


class Fastboot:
    """Builds argument lists for a specific fastboot executable and device."""

    def __init__(self, exe: Path | None, serial: str | None = None) -> None:
        self.exe = Path(exe) if exe else None
        self.serial = serial or None

    @property
    def available(self) -> bool:
        return self.exe is not None and self.exe.exists()

    def args(self, *arguments: str, serial: str | None = None) -> list[str]:
        if not self.exe:
            raise RuntimeError("fastboot.exe was not found.")
        target = serial if serial is not None else self.serial
        prefix = ["-s", target] if target else []
        return [str(self.exe), *prefix, *[str(a) for a in arguments]]

    def devices_args(self) -> list[str]:
        return self.args("devices", serial="")

    def getvar_args(self, variable: str) -> list[str]:
        return self.args("getvar", variable)

    def getvar_all_args(self) -> list[str]:
        return self.args("getvar", "all")

    def flash_args(self, partition: str, image: str | Path, *, disable_verity: bool = False,
                   disable_verification: bool = False) -> list[str]:
        args = ["flash"]
        if disable_verity:
            args.append("--disable-verity")
        if disable_verification:
            args.append("--disable-verification")
        args.extend([partition, str(image)])
        return self.args(*args)

    def verity_flash_args(self, image: str | Path) -> list[str]:
        """Same flag order as the batch file: flags before the ``flash`` subcommand."""
        return self.args("--disable-verity", "--disable-verification", "flash", "vbmeta", str(image))

    def erase_args(self, partition: str) -> list[str]:
        return self.args("erase", partition)

    def reboot_args(self, target: str = "") -> list[str]:
        return self.args("reboot", target) if target else self.args("reboot")

    def reboot_bootloader_args(self) -> list[str]:
        return self.args("reboot", "bootloader")

    def reboot_fastboot_args(self) -> list[str]:
        return self.args("reboot", "fastboot")

    def reboot_recovery_args(self) -> list[str]:
        return self.args("reboot", "recovery")

    def set_active_args(self, slot: str) -> list[str]:
        return self.args(f"--set-active={slot}")

    def unlock_args(self) -> list[str]:
        return self.args("flashing", "unlock")

    def relock_args(self) -> list[str]:
        return self.args("flashing", "relock")


def fastboot_state_text(devices: list[FastbootDevice]) -> str:
    if not devices:
        return "No fastboot device"
    if len(devices) > 1:
        return f"{len(devices)} fastboot devices"
    return "Connected in fastboot"


def split_raw_command(text: str) -> list[str]:
    """Split a typed fastboot argument string into argv without invoking a shell."""
    import shlex

    return shlex.split(text, posix=True)
