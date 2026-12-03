"""GSI and bootloader command builders.

Same flows as the batch file: 11-step install, vbmeta verity, unlock/relock, slot selection. A failed step stops the rest."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .adb import Adb, AdbDevice, parse_adb_devices
from .fastboot import Fastboot, GetvarResult, parse_fastboot_devices, parse_getvar
from .tasks import CommandFailed, OperationError, TaskContext

FASTBOOT_WAIT_TRIES = 30
FASTBOOT_WAIT_DELAY = 2.0

GSI_STEPS = (
    "ADB device detection",
    "adb reboot bootloader",
    "fastboot flash vbmeta (disable verity + verification)",
    "fastboot reboot fastboot",
    "fastboot erase system",
    "fastboot flash product (empty partition)",
    "fastboot flash system_ext (empty partition)",
    "fastboot flash system (GSI)",
    "fastboot reboot recovery",
    "On device: wipe data / factory reset",
    "On device: reboot system now",
)


@dataclass
class GsiParams:
    vbmeta: str
    empty_image: str
    system_image: str
    method: str = "auto"  # auto / adb / fastboot


# ---------------------------------------------------------------------------
# device helpers
# ---------------------------------------------------------------------------
def find_adb_device(ctx: TaskContext, adb: Adb) -> AdbDevice | None:
    result = ctx.run(adb.args("devices", "-l", serial=""), timeout=20, echo=False)
    devices = parse_adb_devices(result.combined_output)
    if adb.serial:
        for device in devices:
            if device.serial == adb.serial:
                return device
    return devices[0] if devices else None


def authorize_adb(ctx: TaskContext, adb: Adb, tries: int = 15,
                  fail_fast_after: int = 4) -> AdbDevice:
    """Wait for an authorized ADB device, mirroring ``:adb_allow``."""
    ctx.note("Waiting for an authorized ADB device...")
    last_state = ""
    for attempt in range(1, tries + 1):
        ctx.check_cancel()
        device = find_adb_device(ctx, adb)
        if device is not None:
            if device.serial:
                adb.serial = device.serial
            if device.authorized:
                ctx.ok(f"ADB device authorized: {device.serial}")
                return device
            last_state = device.state
            ctx.warn(
                f"Device state: {device.state} - allow USB debugging on the phone screen."
            )
        else:
            last_state = ""
            if attempt == 1:
                ctx.warn("No ADB device detected yet.")
            if attempt >= fail_fast_after:
                break
        ctx.sleep(2.0)
    raise OperationError(
        "No authorized ADB device found. Check the cable and allow USB debugging."
        + (f" Last state: {last_state}." if last_state else "")
    )


def find_fastboot_serial(ctx: TaskContext, fb: Fastboot) -> str | None:
    result = ctx.run(fb.args("devices", serial=""), timeout=20, echo=False)
    devices = parse_fastboot_devices(result.combined_output)
    if fb.serial:
        for device in devices:
            if device.serial == fb.serial:
                return device.serial
    if devices:
        return devices[0].serial
    return None


def wait_for_fastboot(ctx: TaskContext, fb: Fastboot, tries: int = FASTBOOT_WAIT_TRIES) -> str:
    for attempt in range(1, tries + 1):
        ctx.check_cancel()
        serial = find_fastboot_serial(ctx, fb)
        if serial:
            fb.serial = serial
            ctx.ok(f"Fastboot device detected: {serial}")
            return serial
        ctx.note(f"Waiting for the device... ({attempt}/{tries})")
        ctx.sleep(FASTBOOT_WAIT_DELAY)
    raise OperationError(
        "Fastboot device not detected. Put the phone in bootloader mode and try again."
    )


def require_fastboot(ctx: TaskContext, fb: Fastboot) -> str:
    serial = find_fastboot_serial(ctx, fb)
    if not serial:
        raise OperationError(
            "No fastboot device detected. Reboot the phone to the bootloader first."
        )
    fb.serial = serial
    return serial


def ensure_bootloader(ctx: TaskContext, adb: Adb, fb: Fastboot, method: str = "auto") -> str:
    """Reach the bootloader using the ADB or Fastboot method (``:go_bootloader``)."""
    serial = find_fastboot_serial(ctx, fb)
    if serial:
        fb.serial = serial
        ctx.ok(f"Fastboot device already detected: {serial}")
        return serial

    if method == "auto":
        method = "adb"

    if method == "fastboot":
        require_fastboot(ctx, fb)
        ctx.note("> fastboot reboot bootloader")
        ctx.run_checked(fb.reboot_bootloader_args(), action="fastboot reboot bootloader", timeout=60)
        ctx.sleep(4.0)
        serial = wait_for_fastboot(ctx, fb, 20)
        ctx.sleep(4.0)
        return serial

    # ADB method (the one the batch file used by default)
    device = authorize_adb(ctx, adb, tries=15)
    if not device.authorized:
        raise OperationError("ADB device is not authorized.")
    ctx.note("> adb reboot bootloader")
    ctx.run_checked(adb.reboot_args("bootloader"), action="adb reboot bootloader", timeout=60)
    ctx.sleep(4.0)
    serial = wait_for_fastboot(ctx, fb, 20)
    ctx.sleep(4.0)
    return serial


def getvar(ctx: TaskContext, fb: Fastboot, key: str) -> GetvarResult:
    result = ctx.run(fb.getvar_args(key), timeout=30)
    return parse_getvar(result.combined_output)


def getvar_all(ctx: TaskContext, fb: Fastboot) -> GetvarResult:
    result = ctx.run(fb.getvar_all_args(), timeout=60)
    return parse_getvar(result.combined_output)


def check_file(path: str, label: str, suffixes: tuple[str, ...] = (".img", ".bin")) -> None:
    if not path:
        raise OperationError(f"Select the {label} first.")
    file_path = Path(path)
    if not file_path.is_file():
        raise OperationError(f"The {label} does not exist: {path}")
    if file_path.stat().st_size == 0:
        raise OperationError(f"The {label} is empty: {path}")
    if file_path.suffix.lower() not in suffixes:
        raise OperationError(f"The {label} has an unexpected file type: {path}")


# ---------------------------------------------------------------------------
# GSI installation
# ---------------------------------------------------------------------------
def validate_gsi_params(params: GsiParams) -> None:
    check_file(params.vbmeta, "vbmeta image")
    check_file(params.empty_image, "empty partition image")
    check_file(params.system_image, "GSI system image")


def install_gsi(ctx: TaskContext, adb: Adb, fb: Fastboot, params: GsiParams) -> None:
    validate_gsi_params(params)
    ctx.step("GSI installation")

    serial = find_fastboot_serial(ctx, fb)
    if serial:
        fb.serial = serial
        ctx.ok("Fastboot device already detected - steps 1 and 2 skipped.")
    elif params.method == "fastboot":
        raise OperationError(
            "No fastboot device detected. Reboot to the bootloader first."
        )
    else:
        serial = ensure_bootloader(ctx, adb, fb, "adb")
    fb.serial = serial

    ctx.step(GSI_STEPS[2])
    ctx.run_checked(
        fb.flash_args(
            "vbmeta", params.vbmeta,
            disable_verity=True, disable_verification=True,
        ),
        action="Flash vbmeta (disable verity)",
        timeout=300,
    )

    ctx.step(GSI_STEPS[3])
    ctx.run_checked(fb.reboot_fastboot_args(), action="Reboot to fastbootd", timeout=120)
    ctx.sleep(5.0)
    fb.serial = wait_for_fastboot(ctx, fb, 30)

    ctx.step(GSI_STEPS[4])
    ctx.run_checked(fb.erase_args("system"), action="Erase system", timeout=300)

    ctx.step(GSI_STEPS[5])
    ctx.run_checked(
        fb.flash_args("product", params.empty_image),
        action="Flash product (empty image)", timeout=600,
    )

    ctx.step(GSI_STEPS[6])
    ctx.run_checked(
        fb.flash_args("system_ext", params.empty_image),
        action="Flash system_ext (empty image)", timeout=600,
    )

    ctx.step(GSI_STEPS[7])
    ctx.run_checked(
        fb.flash_args("system", params.system_image),
        action="Flash system (GSI)", timeout=1800,
    )

    ctx.step(GSI_STEPS[8])
    ctx.run_checked(fb.reboot_recovery_args(), action="Reboot to recovery", timeout=120)
    ctx.ok("Flashing finished - the phone is booting into recovery.")
    ctx.note("Complete the last two steps on the phone:")
    ctx.note("  [10/11] Wipe data / factory reset")
    ctx.note("  [11/11] Reboot system now")
    ctx.progress(100, "Flashing finished")


# ---------------------------------------------------------------------------
# verity / bootloader / slot
# ---------------------------------------------------------------------------
def disable_verity(ctx: TaskContext, adb: Adb, fb: Fastboot, vbmeta: str,
                   method: str = "auto") -> None:
    check_file(vbmeta, "vbmeta image")
    ctx.step("Disable verity / verification")
    serial = ensure_bootloader(ctx, adb, fb, method)
    fb.serial = serial

    ctx.note("> fastboot reboot fastboot")
    ctx.run_checked(fb.reboot_fastboot_args(), action="Reboot to fastbootd", timeout=120)
    ctx.sleep(5.0)
    fb.serial = wait_for_fastboot(ctx, fb, 30)

    ctx.note("> fastboot --disable-verity --disable-verification flash vbmeta")
    ctx.run_checked(fb.verity_flash_args(vbmeta), action="Flash vbmeta", timeout=300)
    ctx.ok("Verity and verification disabled.")


def unlock_bootloader(ctx: TaskContext, fb: Fastboot, relock: bool = False) -> None:
    require_fastboot(ctx, fb)
    action = "relock" if relock else "unlock"
    ctx.step(f"Bootloader {action}")
    args = fb.relock_args() if relock else fb.unlock_args()
    result = ctx.run(args, timeout=180)
    if not result.ok:
        raise CommandFailed(f"fastboot flashing {action}", result)
    ctx.ok(
        f"fastboot flashing {action} command sent. Confirm on the device screen if asked."
    )


def set_active_slot(ctx: TaskContext, fb: Fastboot, slot: str) -> None:
    slot = slot.lower()
    if slot not in {"a", "b"}:
        raise OperationError("Choose slot A or slot B.")
    require_fastboot(ctx, fb)
    ctx.step(f"Set active slot {slot.upper()}")
    ctx.run_checked(fb.set_active_args(slot), action="Set active slot", timeout=120)
    current = getvar(ctx, fb, "current-slot")
    if current.value("current-slot"):
        ctx.ok(f"Active slot is now: {current.value('current-slot')}")
    else:
        ctx.warn("The device did not report current-slot; verify on the device.")
