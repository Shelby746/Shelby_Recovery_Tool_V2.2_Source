"""Transsion debloat calls through ADB.

Uninstall and restore keep the batch commands. Disable and enable are separate actions."""

from __future__ import annotations

from dataclasses import dataclass, field

from .adb import Adb, parse_packages
from .packages import ALL_PACKAGES, SAFE_PACKAGES
from .tasks import TaskContext

ADB_TIMEOUT = 60.0


@dataclass
class ScanResult:
    installed: set[str] = field(default_factory=set)
    known: set[str] = field(default_factory=set)
    enabled: set[str] = field(default_factory=set)
    disabled: set[str] = field(default_factory=set)
    listed_installed: int = 0
    listed_total: int = 0

    def is_installed(self, package: str) -> bool:
        return package in self.installed

    def is_known(self, package: str) -> bool:
        return package in self.known

    def is_disabled(self, package: str) -> bool:
        return package in self.disabled

    @property
    def safe_installed(self) -> int:
        return sum(1 for package in SAFE_PACKAGES if package in self.installed)

    @property
    def all_installed(self) -> int:
        return sum(1 for package in ALL_PACKAGES if package in self.installed)


@dataclass
class ActionResult:
    action: str = ""
    ok: int = 0
    skipped: int = 0
    failed: int = 0
    total: int = 0

    def line(self) -> str:
        return (
            f"{self.action}: {self.ok} succeeded, {self.skipped} skipped, "
            f"{self.failed} failed of {self.total}"
        )


def _run_text(ctx: TaskContext, adb: Adb, *arguments: str, timeout: float = ADB_TIMEOUT) -> str:
    result = ctx.run(adb.args(*arguments), timeout=timeout)
    return result.combined_output


def _list_packages(ctx: TaskContext, adb: Adb, *flags: str) -> set[str]:
    # exec-out avoids shell line-ending mangling; fall back when a device
    # truncates or refuses the stream.
    text = _run_text(ctx, adb, "exec-out", "pm", "list", "packages", *flags)
    if len(text.strip()) < 10:
        text = _run_text(ctx, adb, "shell", "pm", "list", "packages", *flags)
    return parse_packages(text)


def scan(ctx: TaskContext, adb: Adb) -> ScanResult:
    ctx.step("Reading the package list from the device")
    ctx.note("> adb exec-out pm list packages")
    installed = _list_packages(ctx, adb)
    if not installed:
        raise RuntimeError(
            "Could not read the package list. Unlock the device and allow USB debugging."
        )
    known = installed | _list_packages(ctx, adb, "-u")
    enabled = _list_packages(ctx, adb, "-e")
    disabled = _list_packages(ctx, adb, "-d")

    result = ScanResult(
        installed=installed,
        known=known,
        enabled=enabled,
        disabled=disabled,
        listed_installed=len(installed),
        listed_total=len(known),
    )
    ctx.ok(
        f"Device reports {len(installed)} installed packages "
        f"({len(known)} known including removed)."
    )
    ctx.note(
        f"Listed apps installed now: safe {result.safe_installed}/{len(SAFE_PACKAGES)}, "
        f"all-in-one {result.all_installed}/{len(ALL_PACKAGES)}."
    )
    return result


def _classify(output: str) -> str:
    text = output.strip().lower()
    if not text:
        return "failed"
    if "success" in text:
        return "ok"
    if "not installed" in text or "unknown package" in text or "does not exist" in text:
        return "skip"
    if "installed for user" in text or "new state: enabled" in text:
        return "ok"
    if "new state: disabled" in text:
        return "ok"
    return "failed"


def _first_line(output: str) -> str:
    for line in output.splitlines():
        line = line.strip()
        if line and not line.lower().startswith("warning"):
            return line
    return ""


def _apply(ctx: TaskContext, adb: Adb, packages: list[str], action: str,
           command_builder, timeout: float = ADB_TIMEOUT) -> ActionResult:
    unique: list[str] = []
    seen: set[str] = set()
    for package in packages:
        if package and package not in seen:
            seen.add(package)
            unique.append(package)

    result = ActionResult(action=action, total=len(unique))
    for index, package in enumerate(unique, start=1):
        ctx.check_cancel()
        result_line = ctx.run(adb.args(*command_builder(package)), timeout=timeout)
        output = result_line.combined_output
        verdict = _classify(output)
        prefix = f"[{index:>3}/{len(unique)}]"
        if verdict == "ok":
            result.ok += 1
            ctx.ok(f"{prefix} {action.upper():<8} {package}")
        elif verdict == "skip":
            result.skipped += 1
            ctx.warn(f"{prefix} SKIPPED  {package} - {_first_line(output) or 'not installed'}")
        else:
            result.failed += 1
            ctx.error(f"{prefix} FAILED   {package} - {_first_line(output) or 'no output'}")
        ctx.progress(int(index * 100 / max(1, len(unique))), package)

    ctx.note(result.line())
    return result


def remove_packages(ctx: TaskContext, adb: Adb, packages: list[str]) -> ActionResult:
    """Remove packages for user 0 while keeping their data (BAT behaviour)."""
    return _apply(
        ctx, adb, packages, "Removed",
        lambda package: ("shell", "pm", "uninstall", "-k", "--user", "0", package),
    )


def restore_packages(ctx: TaskContext, adb: Adb, packages: list[str]) -> ActionResult:
    return _apply(
        ctx, adb, packages, "Restored",
        lambda package: ("shell", "cmd", "package", "install-existing", "--user", "0", package),
    )


def disable_packages(ctx: TaskContext, adb: Adb, packages: list[str]) -> ActionResult:
    return _apply(
        ctx, adb, packages, "Disabled",
        lambda package: ("shell", "pm", "disable-user", "--user", "0", package),
    )


def enable_packages(ctx: TaskContext, adb: Adb, packages: list[str]) -> ActionResult:
    return _apply(
        ctx, adb, packages, "Enabled",
        lambda package: ("shell", "pm", "enable", "--user", "0", package),
    )
