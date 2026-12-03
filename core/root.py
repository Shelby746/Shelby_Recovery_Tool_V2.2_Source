"""Root deployment workflows.

The boot image must already be patched with Magisk on the phone. This module only flashes it and the stock vbmeta."""

from __future__ import annotations

from dataclasses import dataclass

from .adb import Adb
from .fastboot import Fastboot
from .gsi import check_file, ensure_bootloader
from .tasks import TaskContext


@dataclass
class RootParams:
    boot_image: str
    vbmeta: str = ""
    method: str = "auto"  # auto / adb / fastboot


def flash_boot(ctx: TaskContext, adb: Adb, fb: Fastboot, boot_image: str,
               method: str = "auto") -> None:
    check_file(boot_image, "boot image")
    ctx.step("Flash boot image")
    serial = ensure_bootloader(ctx, adb, fb, method)
    fb.serial = serial
    ctx.run_checked(fb.flash_args("boot", boot_image), action="Flash boot", timeout=600)
    ctx.ok("Boot image flashed.")


def automated_root(ctx: TaskContext, adb: Adb, fb: Fastboot, params: RootParams) -> None:
    check_file(params.boot_image, "patched boot image")
    check_file(params.vbmeta, "stock vbmeta image")
    ctx.step("Automated root deployment")
    ctx.note("The bootloader must already be unlocked.")
    method = params.method if params.method in {"adb", "fastboot"} else "adb"

    ctx.step("[1/4] Reboot to bootloader")
    serial = ensure_bootloader(ctx, adb, fb, method)
    fb.serial = serial

    ctx.step("[2/4] fastboot flash boot")
    ctx.run_checked(fb.flash_args("boot", params.boot_image), action="Flash patched boot", timeout=600)

    ctx.step("[3/4] fastboot --disable-verity --disable-verification flash vbmeta")
    ctx.run_checked(fb.verity_flash_args(params.vbmeta), action="Flash stock vbmeta", timeout=300)

    ctx.step("[4/4] fastboot reboot")
    ctx.run_checked(fb.reboot_args(), action="Reboot", timeout=120)
    ctx.ok("Root deployment finished - the device is rebooting.")
