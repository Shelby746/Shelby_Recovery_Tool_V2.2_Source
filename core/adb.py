"""ADB argument builders and output parsers.

No command is run here. The pages and operations modules call these builders."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

ADB_STATES = {"device", "offline", "unauthorized", "authorizing", "recovery",
              "sideload", "bootloader", "rescue", "no permissions"}


@dataclass(frozen=True)
class AdbDevice:
    serial: str
    state: str
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def authorized(self) -> bool:
        return self.state == "device"

    @property
    def model(self) -> str:
        return self.fields.get("model", "")

    @property
    def product(self) -> str:
        return self.fields.get("product", "")

    @property
    def device(self) -> str:
        return self.fields.get("device", "")

    @property
    def transport_id(self) -> str:
        return self.fields.get("transport_id", "")

    @property
    def label(self) -> str:
        name = self.model.replace("_", " ").strip()
        return f"{name} ({self.serial})" if name else self.serial

    @property
    def status_text(self) -> str:
        mapping = {
            "device": "Connected",
            "unauthorized": "Unauthorized - allow USB debugging on the device",
            "offline": "Offline",
            "recovery": "Connected in recovery",
            "sideload": "Connected in sideload",
            "bootloader": "Connected in bootloader",
            "authorizing": "Authorizing",
        }
        return mapping.get(self.state, self.state.title())


def parse_adb_devices(text: str) -> list[AdbDevice]:
    """Parse ``adb devices -l`` output, tolerating daemon noise and blank lines."""
    devices: list[AdbDevice] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("list of devices"):
            continue
        if line.startswith("*") or lower.startswith("adb server") or "daemon" in lower:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state not in ADB_STATES and not state.startswith("no "):
            continue
        fields: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                fields[key] = value
        devices.append(AdbDevice(serial=serial, state=state, fields=fields))
    return devices


def pick_device(devices: list[AdbDevice], serial: str | None = None) -> AdbDevice | None:
    if not devices:
        return None
    if serial:
        for device in devices:
            if device.serial == serial:
                return device
    return devices[0]


PROP_RE = re.compile(r"^\[([^\]]+)\]:\s*\[(.*)\]$")


def parse_getprop(text: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for raw in text.splitlines():
        match = PROP_RE.match(raw.strip())
        if match:
            props[match.group(1)] = match.group(2)
    return props


def android_version(props: dict[str, str]) -> str:
    release = props.get("ro.build.version.release", "")
    sdk = props.get("ro.build.version.sdk", "")
    if release and sdk:
        return f"Android {release} (API {sdk})"
    return release or (f"API {sdk}" if sdk else "")


def device_summary(props: dict[str, str]) -> dict[str, str]:
    return {
        "model": props.get("ro.product.model", props.get("ro.product.vendor.model", "")),
        "manufacturer": props.get("ro.product.manufacturer", props.get("ro.product.vendor.manufacturer", "")),
        "brand": props.get("ro.product.brand", ""),
        "device": props.get("ro.product.device", ""),
        "android": android_version(props),
        "build": props.get("ro.build.display.id", ""),
        "fingerprint": props.get("ro.build.fingerprint", ""),
        "security_patch": props.get("ro.build.version.security_patch", ""),
        "bootloader": props.get("ro.bootloader", ""),
        "serial": props.get("ro.serialno", ""),
        "slot": props.get("ro.boot.slot_suffix", "").strip("_"),
        "abi": props.get("ro.product.cpu.abi", ""),
        "encryption": props.get("ro.crypto.state", ""),
        "verified_boot": props.get("ro.boot.verifiedbootstate", ""),
        "unlocked": props.get("ro.boot.flash.locked", ""),
    }


def parse_battery(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        if key in {"level", "status", "health", "present", "powered", "ac powered",
                   "usb powered", "wireless powered", "temperature", "voltage",
                   "technology", "charge counter", "scale"}:
            values[key] = value.strip()
    if "scale" in values and "level" in values:
        try:
            percent = int(values["level"]) * 100 // max(1, int(values["scale"]))
            values["percent"] = str(percent)
        except ValueError:
            pass
    if "temperature" in values:
        try:
            values["temperature_c"] = f"{int(values['temperature']) / 10:.1f}"
        except ValueError:
            pass
    if "status" in values:
        values["status_text"] = {
            "1": "Unknown", "2": "Charging", "3": "Discharging", "4": "Not charging",
            "5": "Full",
        }.get(values["status"], values["status"])
    return values


def parse_df(text: str) -> list[dict[str, str]]:
    """Parse ``adb shell df`` output into rows for the storage table."""
    rows: list[dict[str, str]] = []
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return rows
    header = lines[0].lower()
    has_header = "filesystem" in header or "size" in header
    body = lines[1:] if has_header else lines
    for line in body:
        parts = line.split()
        if len(parts) < 5:
            continue
        filesystem, size, used, free = parts[0], parts[1], parts[2], parts[3]
        mount = parts[-1]
        rows.append({
            "filesystem": filesystem,
            "size": size,
            "used": used,
            "free": free,
            "use_percent": parts[4],
            "mount": mount,
        })
    return rows


def parse_packages(text: str) -> set[str]:
    packages: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("package:"):
            packages.add(line.split(":", 1)[1].strip())
        elif line.startswith("package "):
            packages.add(line.split()[1].strip())
    return packages


def looks_like_output(text: str) -> bool:
    return len(text.strip()) >= 10


class Adb:
    """Builds argument lists for a specific ADB executable and device."""

    def __init__(self, exe: Path | None, serial: str | None = None) -> None:
        self.exe = Path(exe) if exe else None
        self.serial = serial or None

    @property
    def available(self) -> bool:
        return self.exe is not None and self.exe.exists()

    def args(self, *arguments: str, serial: str | None = None) -> list[str]:
        if not self.exe:
            raise RuntimeError("adb.exe was not found.")
        target = serial if serial is not None else self.serial
        prefix = ["-s", target] if target else []
        return [str(self.exe), *prefix, *[str(a) for a in arguments]]

    # Common command shapes kept in one place so pages cannot drift.
    def devices_args(self) -> list[str]:
        return self.args("devices", "-l", serial="")

    def shell_args(self, *command: str) -> list[str]:
        return self.args("shell", *command)

    def exec_out_args(self, *command: str) -> list[str]:
        return self.args("exec-out", *command)

    def reboot_args(self, mode: str = "") -> list[str]:
        if mode:
            return self.args("reboot", mode)
        return self.args("reboot")

    def install_args(self, apk: str | Path, replace: bool = True) -> list[str]:
        args = ["install"]
        if replace:
            args.append("-r")
        args.append(str(apk))
        return self.args(*args)

    def uninstall_args(self, package: str, keep_data: bool = False) -> list[str]:
        args = ["uninstall"]
        if keep_data:
            args.append("-k")
        args.append(package)
        return self.args(*args)

    def push_args(self, local: str | Path, remote: str) -> list[str]:
        return self.args("push", str(local), remote)

    def pull_args(self, remote: str, local: str | Path) -> list[str]:
        return self.args("pull", remote, str(local))

    def logcat_args(self, tail: int | None = None, clear: bool = False) -> list[str]:
        args = ["logcat", "-v", "time"]
        if clear:
            args.append("-c")
        elif tail:
            args.extend(["-d", "-t", str(tail)])
        return self.args(*args)


def adb_state_text(devices: list[AdbDevice]) -> str:
    if not devices:
        return "No ADB device"
    if len(devices) > 1:
        return f"{len(devices)} ADB devices"
    device = devices[0]
    return device.status_text
