"""ADB and Fastboot helpers shared by the pages.

Each function runs inside core.tasks.TaskContext and returns parsed data for the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .adb import (
    Adb, AdbDevice, android_version, device_summary, parse_adb_devices,
    parse_battery, parse_df, parse_getprop, parse_packages,
)
from .fastboot import Fastboot, GetvarResult, parse_fastboot_devices, parse_getvar
from .tasks import OperationError, TaskContext


@dataclass
class DeviceInfo:
    props: dict[str, str] = field(default_factory=dict)
    summary: dict[str, str] = field(default_factory=dict)
    serial: str = ""

    def get(self, key: str, default: str = "") -> str:
        return self.summary.get(key, default)


def collect_device_info(ctx: TaskContext, adb: Adb, serial: str = "") -> DeviceInfo:
    if not adb.available:
        raise OperationError("adb.exe was not found.")
    ctx.step("Reading device properties")
    result = ctx.run_checked(adb.args("shell", "getprop", serial=serial or adb.serial),
                             action="adb shell getprop", timeout=60)
    props = parse_getprop(result.stdout)
    if not props:
        raise OperationError("The device returned no properties.")
    summary = device_summary(props)
    ctx.ok(
        f"{summary.get('manufacturer', '')} {summary.get('model', '')}".strip()
        + (f" - {android_version(props)}" if android_version(props) else "")
    )
    return DeviceInfo(props=props, summary=summary, serial=serial or adb.serial or "")


def collect_battery(ctx: TaskContext, adb: Adb, serial: str = "") -> dict[str, str]:
    ctx.step("Reading battery information")
    result = ctx.run_checked(adb.args("shell", "dumpsys", "battery", serial=serial or adb.serial),
                             action="adb shell dumpsys battery", timeout=60)
    values = parse_battery(result.stdout)
    if not values:
        raise OperationError("The device returned no battery information.")
    return values


def collect_storage(ctx: TaskContext, adb: Adb, serial: str = "") -> list[dict[str, str]]:
    ctx.step("Reading storage information")
    result = ctx.run_checked(adb.args("shell", "df", serial=serial or adb.serial),
                             action="adb shell df", timeout=60)
    rows = parse_df(result.stdout)
    if not rows:
        raise OperationError("The device returned no storage information.")
    return rows


def collect_packages(ctx: TaskContext, adb: Adb, serial: str = "") -> set[str]:
    ctx.step("Reading package list")
    result = ctx.run_checked(adb.args("shell", "pm", "list", "packages",
                                      serial=serial or adb.serial),
                             action="adb shell pm list packages", timeout=120)
    packages = parse_packages(result.stdout)
    if not packages:
        raise OperationError("The device returned no packages.")
    ctx.ok(f"{len(packages)} packages installed.")
    return packages


def list_adb_devices(ctx: TaskContext, adb: Adb) -> list[AdbDevice]:
    result = ctx.run_checked(adb.args("devices", "-l", serial=""), action="adb devices", timeout=30)
    devices = parse_adb_devices(result.combined_output)
    if not devices:
        ctx.warn("No ADB device detected.")
    for device in devices:
        ctx.note(f"{device.serial}  {device.state}  {device.model}")
    return devices


def list_fastboot_devices(ctx: TaskContext, fb: Fastboot) -> list[str]:
    result = ctx.run_checked(fb.args("devices", serial=""), action="fastboot devices", timeout=30)
    devices = parse_fastboot_devices(result.combined_output)
    if not devices:
        ctx.warn("No fastboot device detected.")
    for device in devices:
        ctx.note(f"{device.serial}  {device.state}")
    return [device.serial for device in devices]


def adb_reboot(ctx: TaskContext, adb: Adb, mode: str = "") -> None:
    label = {
        "": "system", "system": "system", "recovery": "recovery",
        "bootloader": "bootloader", "download": "download mode",
    }.get(mode, mode)
    ctx.step(f"Reboot to {label}")
    ctx.run_checked(adb.reboot_args(mode), action=f"adb reboot {mode}".strip(), timeout=60)
    ctx.ok("Reboot command sent.")


def adb_server_restart(ctx: TaskContext, adb: Adb) -> None:
    ctx.step("Restart ADB server")
    ctx.run_checked(adb.args("kill-server", serial=""), action="adb kill-server", timeout=30)
    ctx.run_checked(adb.args("start-server", serial=""), action="adb start-server", timeout=60)
    ctx.ok("ADB server restarted.")


def adb_server_kill(ctx: TaskContext, adb: Adb) -> None:
    ctx.step("Stop ADB server")
    ctx.run_checked(adb.args("kill-server", serial=""), action="adb kill-server", timeout=30)
    ctx.ok("ADB server stopped.")


def adb_connect(ctx: TaskContext, adb: Adb, address: str) -> None:
    if not address.strip():
        raise OperationError("Enter a device address (host:port).")
    ctx.step(f"Connect {address.strip()}")
    ctx.run_checked(adb.args("connect", address.strip(), serial=""),
                    action="adb connect", timeout=30)


def install_apk(ctx: TaskContext, adb: Adb, apk: str, replace: bool = True) -> None:
    path = Path(apk)
    if not path.is_file():
        raise OperationError("Select an APK file first.")
    if path.suffix.lower() != ".apk":
        raise OperationError("The selected file is not an APK.")
    ctx.step(f"Install {path.name}")
    ctx.run_checked(adb.install_args(path, replace=replace), action="adb install", timeout=600)
    ctx.ok("APK installed.")


def uninstall_package(ctx: TaskContext, adb: Adb, package: str, keep_data: bool = False) -> None:
    package = package.strip()
    if not package:
        raise OperationError("Enter a package name.")
    ctx.step(f"Uninstall {package}")
    ctx.run_checked(adb.uninstall_args(package, keep_data=keep_data),
                    action="adb uninstall", timeout=180)
    ctx.ok("Package uninstalled.")


def push_file(ctx: TaskContext, adb: Adb, local: str, remote: str) -> None:
    source = Path(local)
    if not source.is_file():
        raise OperationError("Select a local file to push.")
    if not remote.strip():
        raise OperationError("Enter the destination path on the device.")
    ctx.step(f"Push {source.name}")
    ctx.run_checked(adb.push_args(source, remote.strip()), action="adb push", timeout=1800)


def pull_file(ctx: TaskContext, adb: Adb, remote: str, local_dir: str) -> None:
    if not remote.strip():
        raise OperationError("Enter the path on the device to pull.")
    if not local_dir.strip():
        raise OperationError("Select a destination folder.")
    ctx.step(f"Pull {remote.strip()}")
    ctx.run_checked(adb.pull_args(remote.strip(), local_dir), action="adb pull", timeout=1800)


def logcat_snapshot(ctx: TaskContext, adb: Adb, lines: int = 250) -> None:
    ctx.step(f"Logcat snapshot ({lines} lines)")
    ctx.run_checked(adb.logcat_args(tail=lines), action="adb logcat", timeout=120)


def logcat_follow(ctx: TaskContext, adb: Adb) -> None:
    ctx.step("Live logcat - press Cancel to stop")
    ctx.note("Streaming logcat. The operation ends when you press Cancel.")
    ctx.run(adb.logcat_args(), timeout=None)


def fastboot_getvar(ctx: TaskContext, fb: Fastboot) -> GetvarResult:
    ctx.step("Fastboot getvar")
    result = ctx.run(fb.getvar_all_args(), timeout=90)
    parsed = parse_getvar(result.combined_output)
    if not parsed.values and not parsed.failed:
        raise OperationError("The device did not return any variables.")
    ctx.ok(f"{len(parsed.values)} variables reported.")
    return parsed


def fastboot_getvar_one(ctx: TaskContext, fb: Fastboot, variable: str) -> GetvarResult:
    result = ctx.run(fb.getvar_args(variable), timeout=30)
    return parse_getvar(result.combined_output)


def fastboot_flash(ctx: TaskContext, fb: Fastboot, partition: str, image: str) -> None:
    path = Path(image)
    if not path.is_file():
        raise OperationError("Select an image file first.")
    partition = partition.strip()
    if not partition:
        raise OperationError("Enter the target partition.")
    ctx.step(f"Flash {partition}")
    ctx.run_checked(fb.flash_args(partition, path),
                    action=f"fastboot flash {partition}", timeout=1800)


def fastboot_erase(ctx: TaskContext, fb: Fastboot, partition: str) -> None:
    partition = partition.strip()
    if not partition:
        raise OperationError("Enter the partition to erase.")
    ctx.step(f"Erase {partition}")
    ctx.run_checked(fb.erase_args(partition),
                    action=f"fastboot erase {partition}", timeout=600)


def fastboot_reboot(ctx: TaskContext, fb: Fastboot, target: str = "") -> None:
    ctx.step(f"Reboot {target or 'system'}")
    ctx.run_checked(fb.reboot_args(target), action="fastboot reboot", timeout=60)


def fastboot_get_active_slot(ctx: TaskContext, fb: Fastboot) -> str:
    result = fastboot_getvar_one(ctx, fb, "current-slot")
    return result.value("current-slot")
