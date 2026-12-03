"""Root image deployment.

The boot image is patched on the phone with Magisk; this page only flashes it."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from core.root import RootParams, automated_root, flash_boot
from core.tasks import OperationError
from core.gsi import check_file
from ui.widgets import (
    Card, ConfirmDialog, DeviceStrip, FileField, Page, Pill, ReflowGrid,
    StepList, make_button,
)

ROOT_STEPS = (
    "Reboot to bootloader",
    "Flash patched boot image",
    "Flash stock vbmeta",
    "Reboot system",
)


class RootPage(Page):
    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self._current_step = -1

        strips = QHBoxLayout()
        strips.setSpacing(16)
        self.adb_strip = DeviceStrip("ADB device", "adb", compact=True)
        self.adb_strip.refresh_requested.connect(app.refresh_devices)
        self.adb_strip.serial_changed.connect(self._adb_changed)
        strips.addWidget(self.adb_strip, 1)
        self.fb_strip = DeviceStrip("Fastboot device", "fastboot", compact=True)
        self.fb_strip.refresh_requested.connect(app.refresh_devices)
        self.fb_strip.serial_changed.connect(self._fb_changed)
        strips.addWidget(self.fb_strip, 1)
        self.add_layout(strips)

        grid = ReflowGrid()
        grid.setSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        # -- images ------------------------------------------------------
        images = Card(
            "Root images",
            "Use a boot image patched by Magisk for this exact firmware build.",
            "root",
        )
        self.boot_field = FileField(
            "Patched boot image", "file", "Disk images (*.img *.bin);;All files (*.*)",
            "boot.img patched by Magisk",
        )
        self.vbmeta_field = FileField(
            "Stock vbmeta image", "file", "Disk images (*.img *.bin);;All files (*.*)",
            "Stock vbmeta from the same firmware",
        )
        images.add(self.boot_field)
        images.add(self.vbmeta_field)

        method_row = QHBoxLayout()
        method_row.setSpacing(8)
        method_row.addWidget(QLabel("Reach bootloader"))
        self.method_combo = QComboBox()
        self.method_combo.addItem("ADB method (recommended)", "auto")
        self.method_combo.addItem("Already in bootloader / fastbootd", "fastboot")
        method_row.addWidget(self.method_combo, 1)
        images.add_layout(method_row)

        self.image_state = Pill("No images", "muted")
        images.add(self.image_state)

        flash_row = QHBoxLayout()
        flash_row.setSpacing(8)
        flash_row.addStretch(1)
        self.flash_boot_button = make_button("Flash boot image", "secondary", "upload")
        self.flash_boot_button.clicked.connect(self._flash_boot)
        flash_row.addWidget(self.flash_boot_button)
        self.auto_button = make_button("Automated root", "primary", "bolt")
        self.auto_button.clicked.connect(self._automated)
        flash_row.addWidget(self.auto_button)
        images.add_layout(flash_row)
        grid.addWidget(images, 0, 0)

        # -- steps -------------------------------------------------------
        steps_card = Card(
            "Automated root sequence",
            "The same four commands as the batch menu entry.",
            "list",
        )
        self.steps = StepList(ROOT_STEPS)
        steps_card.add(self.steps)
        state_row = QHBoxLayout()
        state_row.addStretch(1)
        self.step_state = Pill("Not started", "muted")
        state_row.addWidget(self.step_state)
        steps_card.add_layout(state_row)
        self.step_note = QLabel("")
        self.step_note.setObjectName("Tiny")
        self.step_note.setWordWrap(True)
        steps_card.add(self.step_note)
        grid.addWidget(steps_card, 0, 1)

        # -- prerequisites ----------------------------------------------
        prereq = Card(
            "Before you start",
            "These conditions are not checked automatically.",
            "shield",
        )
        for text in (
            "The bootloader is already unlocked.",
            "The boot image was patched with Magisk for the installed firmware.",
            "The stock vbmeta file comes from the same firmware build.",
        ):
            label = QLabel(f"  •  {text}")
            label.setWordWrap(True)
            prereq.add(label)
        grid.addWidget(prereq, 1, 0)

        # -- device ------------------------------------------------------
        device = Card(
            "Device preparation",
            "Move the phone to a state where the selected method can run.",
            "phone",
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        detect = make_button("Detect devices", "secondary", "search")
        detect.clicked.connect(self._detect)
        boot_btn = make_button("Reboot to bootloader", "secondary", "fastboot")
        boot_btn.clicked.connect(self._reboot_bootloader)
        row.addWidget(detect)
        row.addWidget(boot_btn)
        row.addStretch(1)
        device.add_layout(row)
        self.device_note = QLabel("")
        self.device_note.setObjectName("Tiny")
        self.device_note.setWordWrap(True)
        device.add(self.device_note)
        grid.addWidget(device, 1, 1)

        self.add(grid)
        self.add_stretch()

    # -- helpers ---------------------------------------------------------
    def _adb_changed(self, serial: str) -> None:
        self.app.selected_adb = serial or None

    def _fb_changed(self, serial: str) -> None:
        self.app.selected_fastboot = serial or None

    def _method(self) -> str:
        return "fastboot" if self.method_combo.currentData() == "fastboot" else "auto"

    def _remember(self) -> None:
        settings = self.app.settings
        settings.remember_recent("boot_image", self.boot_field.path())
        settings.remember_recent("vbmeta", self.vbmeta_field.path())
        settings.save()

    def _images_ok(self, need_vbmeta: bool) -> bool:
        try:
            check_file(self.boot_field.path(), "patched boot image")
            if need_vbmeta:
                check_file(self.vbmeta_field.path(), "stock vbmeta image")
        except OperationError as exc:
            self.app.toast(str(exc), "error")
            return False
        return True

    # -- snapshot --------------------------------------------------------
    def on_snapshot(self, snapshot) -> None:
        adb_devices = [(d.serial, d.label) for d in snapshot.adb_devices]
        fb_devices = [(d.serial, d.label) for d in snapshot.fastboot_devices]
        if not snapshot.adb_available:
            adb_state, adb_tone = "adb missing", "error"
        elif any(d.state == "unauthorized" for d in snapshot.adb_devices):
            adb_state, adb_tone = "Unauthorized", "warn"
        elif adb_devices:
            adb_state, adb_tone = "Connected", "ok"
        else:
            adb_state, adb_tone = "No device", "muted"
        self.adb_strip.set_devices(adb_devices, adb_state, adb_tone)

        if not snapshot.fastboot_available:
            fb_state, fb_tone = "fastboot missing", "error"
        elif fb_devices:
            fb_state, fb_tone = "Connected", "ok"
        else:
            fb_state, fb_tone = "No device", "muted"
        self.fb_strip.set_devices(fb_devices, fb_state, fb_tone)

        adb_serials = [serial for serial, _label in adb_devices]
        desired_adb = self.app.selected_adb if self.app.selected_adb in adb_serials else (
            adb_serials[0] if adb_serials else ""
        )
        if desired_adb:
            self.adb_strip.select(desired_adb)
            self.app.selected_adb = desired_adb
        else:
            self.app.selected_adb = None

        fb_serials = [serial for serial, _label in fb_devices]
        desired_fb = self.app.selected_fastboot if self.app.selected_fastboot in fb_serials else (
            fb_serials[0] if fb_serials else ""
        )
        if desired_fb:
            self.fb_strip.select(desired_fb)
            self.app.selected_fastboot = desired_fb
        else:
            self.app.selected_fastboot = None

        if not snapshot.fastboot_available:
            self.device_note.setText(
                "fastboot.exe was not found. Set the platform-tools path in Settings."
            )
        elif fb_devices:
            self.device_note.setText("Fastboot device ready. The selected serial will be used.")
        else:
            self.device_note.setText(
                "No fastboot device yet. Use the button below to reboot."
            )

    # -- workflows -------------------------------------------------------
    def _flash_boot(self) -> None:
        if not self._images_ok(need_vbmeta=False):
            return
        if not ConfirmDialog.ask(
            self, "Flash boot image",
            "Flash the patched boot image to the boot partition?",
            "Flash boot",
            phrase="FLASH",
            details=[
                f"Boot image: {self.boot_field.path()}",
                "The selected bootloader method will be used.",
            ],
        ):
            return
        self._remember()
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())
        method = self._method()
        self.app.run_task(
            "Flash boot image",
            lambda ctx: flash_boot(ctx, adb, fb, self.boot_field.path(), method),
        )

    def _automated(self) -> None:
        if not self._images_ok(need_vbmeta=True):
            return
        if not ConfirmDialog.ask(
            self, "Automated root deployment",
            "Flash boot, disable verity and reboot the device?",
            "Start root deployment",
            phrase="ROOT",
            details=[
                f"Patched boot: {self.boot_field.path()}",
                f"Stock vbmeta: {self.vbmeta_field.path()}",
                "The bootloader must already be unlocked.",
            ],
        ):
            return
        self._remember()
        self.steps.reset()
        self._current_step = -1
        self.step_state.set_state("Running", "accent")
        params = RootParams(
            boot_image=self.boot_field.path(),
            vbmeta=self.vbmeta_field.path(),
            method=self._method(),
        )
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())

        def job(ctx):
            ctx.signals.step.connect(self._on_step)
            try:
                automated_root(ctx, adb, fb, params)
            finally:
                ctx.signals.step.disconnect(self._on_step)

        self.app.run_task("Automated root", job, on_done=self._done)

    def _on_step(self, text: str) -> None:
        # core.root emits "[1/4]" ... "[4/4]" prefixes; match those instead of
        # guessing at the wording of each command label.
        for index in range(len(ROOT_STEPS)):
            if f"[{index + 1}/4]" in text:
                self._current_step = index
                for position in range(index):
                    self.steps.set_status(position, "done")
                self.steps.set_status(index, "running")
                return

    def _done(self, record) -> None:
        if record.success:
            self.steps.mark_all_done()
            self.step_state.set_state("Complete", "ok")
            self.step_note.setText("Root sequence finished - the device is rebooting.")
            self._current_step = -1
        elif record.cancelled:
            if self._current_step >= 0:
                self.steps.set_status(self._current_step, "skipped")
            self.step_state.set_state("Cancelled", "warn")
        else:
            index = self._current_step if self._current_step >= 0 else 0
            self.steps.set_status(index, "failed")
            self.step_state.set_state("Failed", "error")

    def _detect(self) -> None:
        from core import operations

        adb = self.app.adb()
        fb = self.app.fastboot()
        self.app.run_task(
            "Detect devices",
            lambda ctx: (
                operations.list_adb_devices(ctx, adb),
                operations.list_fastboot_devices(ctx, fb),
            ),
            record=False,
        )

    def _reboot_bootloader(self) -> None:
        from core.gsi import ensure_bootloader

        if not ConfirmDialog.ask(
            self, "Reboot to bootloader",
            "Reboot the phone into the bootloader now?",
            "Reboot", danger=False,
        ):
            return
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())
        method = self._method()

        def job(ctx):
            serial = ensure_bootloader(ctx, adb, fb, method)
            ctx.ok(f"Bootloader ready: {serial}")

        self.app.run_task("Reboot to bootloader", job)

    # -- recents ---------------------------------------------------------
    def on_show(self) -> None:
        recent = self.app.settings.get("recent", default={}) or {}
        if not self.boot_field.path() and recent.get("boot_image"):
            self.boot_field.set_path(recent["boot_image"])
        if not self.vbmeta_field.path() and recent.get("vbmeta"):
            self.vbmeta_field.set_path(recent["vbmeta"])
