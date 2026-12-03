"""GSI installer and bootloader workflows."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from core import operations
from core.gsi import (
    GSI_STEPS, GsiParams, disable_verity, ensure_bootloader, getvar,
    install_gsi, set_active_slot, unlock_bootloader, validate_gsi_params,
)
from core.tasks import OperationError
from ui.widgets import (
    Card, ConfirmDialog, DeviceStrip, FileField, Page, Pill, ReflowGrid,
    StepList, make_button,
)


class GsiPage(Page):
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
            "Installation images",
            "All three images are required by the 11-step GSI flow.",
            "gsi",
        )
        self.vbmeta = FileField(
            "vbmeta image", "file", "Disk images (*.img *.bin);;All files (*.*)"
        )
        self.empty_image = FileField(
            "Empty partition image", "file", "Disk images (*.img *.bin);;All files (*.*)",
            "Used to blank product and system_ext",
        )
        self.system_image = FileField(
            "GSI system image", "file", "Disk images (*.img *.bin);;All files (*.*)"
        )
        for field in (self.vbmeta, self.empty_image, self.system_image):
            images.add(field)

        method_row = QHBoxLayout()
        method_row.setSpacing(8)
        method_row.addWidget(QLabel("Reach bootloader"))
        self.method_combo = QComboBox()
        self.method_combo.addItem("ADB method (recommended)", "auto")
        self.method_combo.addItem("Already in bootloader / fastbootd", "fastboot")
        method_row.addWidget(self.method_combo, 1)
        images.add_layout(method_row)

        start_row = QHBoxLayout()
        start_row.addStretch(1)
        self.start_button = make_button("Start GSI installation", "primary", "bolt")
        self.start_button.clicked.connect(self._start)
        start_row.addWidget(self.start_button)
        images.add_layout(start_row)
        grid.addWidget(images, 0, 0)

        # -- steps -------------------------------------------------------
        steps_card = Card(
            "Installation progress", "The same 11 steps as the batch workflow.", "list"
        )
        self.steps = StepList(GSI_STEPS)
        steps_card.add(self.steps)
        state_row = QHBoxLayout()
        state_row.addStretch(1)
        self.state_pill = Pill("Not started", "muted")
        state_row.addWidget(self.state_pill)
        steps_card.add_layout(state_row)
        self.step_note = QLabel("")
        self.step_note.setObjectName("Tiny")
        self.step_note.setWordWrap(True)
        steps_card.add(self.step_note)
        grid.addWidget(steps_card, 0, 1)

        # -- bootloader / verity -----------------------------------------
        boot = Card(
            "Bootloader & verity",
            "Unlock, relock or disable Android verified boot.",
            "unlock",
        )
        unlock_row = QHBoxLayout()
        unlock_row.setSpacing(8)
        unlock = make_button("Unlock bootloader", "secondary", "unlock")
        unlock.clicked.connect(lambda: self._unlock(False))
        relock = make_button("Relock bootloader", "danger", "lock")
        relock.clicked.connect(lambda: self._unlock(True))
        unlock_row.addWidget(unlock)
        unlock_row.addWidget(relock)
        unlock_row.addStretch(1)
        boot.add_layout(unlock_row)
        boot.add(self._divider())
        verity_row = QHBoxLayout()
        verity_row.setSpacing(8)
        verity = make_button("Disable verity (vbmeta)", "secondary", "shield")
        verity.clicked.connect(self._disable_verity)
        verity_row.addWidget(verity)
        verity_row.addStretch(1)
        boot.add_layout(verity_row)
        grid.addWidget(boot, 1, 0)

        # -- slots / detection -------------------------------------------
        slots = Card(
            "Active slot & detection",
            "Slot commands require a fastboot / fastbootd connection.",
            "chip",
        )
        slot_row = QHBoxLayout()
        slot_row.setSpacing(8)
        slot_row.addWidget(QLabel("Active slot:"))
        self.slot_label = QLabel("-")
        self.slot_label.setObjectName("Muted")
        slot_row.addWidget(self.slot_label)
        slot_row.addStretch(1)
        read_slot = make_button("Read slot", "secondary", "refresh")
        read_slot.clicked.connect(self._read_slot)
        slot_row.addWidget(read_slot)
        slots.add_layout(slot_row)

        set_row = QHBoxLayout()
        set_row.setSpacing(8)
        self.slot_combo = QComboBox()
        self.slot_combo.addItem("Slot A", "a")
        self.slot_combo.addItem("Slot B", "b")
        set_row.addWidget(self.slot_combo, 1)
        set_slot = make_button("Set active slot", "secondary", "check")
        set_slot.clicked.connect(self._set_slot)
        set_row.addWidget(set_slot)
        slots.add_layout(set_row)

        slots.add(self._divider())
        detection_row = QHBoxLayout()
        detection_row.setSpacing(8)
        detect = make_button("Detect devices", "secondary", "search")
        detect.clicked.connect(self._detect)
        boot_btn = make_button("Reboot to bootloader", "secondary", "fastboot")
        boot_btn.clicked.connect(self._reboot_bootloader)
        detection_row.addWidget(detect)
        detection_row.addWidget(boot_btn)
        detection_row.addStretch(1)
        slots.add_layout(detection_row)
        grid.addWidget(slots, 1, 1)

        self.add(grid)
        self.add_stretch()

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _divider():
        from ui.widgets import divider

        return divider()

    def _adb_changed(self, serial: str) -> None:
        self.app.selected_adb = serial or None

    def _fb_changed(self, serial: str) -> None:
        self.app.selected_fastboot = serial or None

    def _method(self) -> str:
        return "fastboot" if self.method_combo.currentData() == "fastboot" else "auto"

    def _remember_images(self) -> None:
        settings = self.app.settings
        settings.remember_recent("vbmeta", self.vbmeta.path())
        settings.remember_recent("empty_image", self.empty_image.path())
        settings.remember_recent("system_image", self.system_image.path())
        settings.save()

    def _on_gsi_step(self, text: str) -> None:
        try:
            index = GSI_STEPS.index(text)
        except ValueError:
            return
        self._current_step = index
        for position in range(index):
            if self.steps.rows[position][2].text() != "Skipped":
                self.steps.set_status(position, "done")
        self.steps.set_status(index, "running")

    def _gsi_done(self, record) -> None:
        if record.success:
            for index in range(9):
                if self.steps.rows[index][2].text() != "Skipped":
                    self.steps.set_status(index, "done")
            self._current_step = -1
            self.state_pill.set_state("Flashing complete", "ok")
            self.step_note.setText(
                "Flashing is complete. Finish step 10 (wipe data / factory reset) "
                "and step 11 (reboot system now) on the phone."
            )
        elif record.cancelled:
            if self._current_step >= 0:
                self.steps.set_status(self._current_step, "skipped")
            self.state_pill.set_state("Cancelled", "warn")
        else:
            index = self._current_step
            if index < 0:
                index = next(
                    (
                        position for position in range(len(GSI_STEPS))
                        if self.steps.rows[position][2].text() == "Pending"
                    ),
                    0,
                )
            self.steps.set_status(index, "failed")
            self.state_pill.set_state("Failed", "error")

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

    # -- installation ----------------------------------------------------
    def _start(self) -> None:
        params = GsiParams(
            vbmeta=self.vbmeta.path(),
            empty_image=self.empty_image.path(),
            system_image=self.system_image.path(),
            method=self._method(),
        )
        try:
            validate_gsi_params(params)
        except OperationError as exc:
            self.app.toast(str(exc), "error")
            return
        if not ConfirmDialog.ask(
            self, "Start GSI installation",
            "Erase system and flash the selected GSI?",
            "Start installation",
            phrase="FLASH",
            details=[
                f"GSI: {params.system_image}",
                f"vbmeta: {params.vbmeta}",
                f"Empty image: {params.empty_image}",
                "The phone boots to recovery when flashing finishes.",
            ],
        ):
            return
        self._remember_images()
        self.steps.reset()
        self._current_step = -1
        self.state_pill.set_state("Running", "accent")
        self.step_note.setText(
            "Do not disconnect the phone. A failed command stops the remaining steps."
        )
        snapshot = getattr(self.app, "snapshot", None)
        skipped_initial = bool(snapshot and snapshot.fastboot_devices)
        if skipped_initial:
            self.steps.set_status(0, "skipped")
            self.steps.set_status(1, "skipped")
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())

        def job(ctx):
            ctx.signals.step.connect(self._on_gsi_step)
            try:
                install_gsi(ctx, adb, fb, params)
            finally:
                ctx.signals.step.disconnect(self._on_gsi_step)

        self.app.run_task("GSI installation", job, on_done=self._gsi_done)

    # -- verity / unlock -------------------------------------------------
    def _disable_verity(self) -> None:
        vbmeta = self.vbmeta.path()
        if not vbmeta:
            self.app.toast("Select the vbmeta image first.", "warn")
            return
        if not ConfirmDialog.ask(
            self, "Disable verity",
            "Disable Android verified boot with this vbmeta image?",
            "Disable verity",
            details=[f"vbmeta: {vbmeta}", "The phone will reboot to fastbootd first."],
        ):
            return
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())
        method = self._method()
        self.app.run_task(
            "Disable verity",
            lambda ctx: disable_verity(ctx, adb, fb, vbmeta, method),
        )

    def _unlock(self, relock: bool) -> None:
        action = "relock" if relock else "unlock"
        if not ConfirmDialog.ask(
            self, f"Bootloader {action}",
            f"Send 'fastboot flashing {action}' to the connected device?",
            f"{action.title()} bootloader",
            phrase=action.upper(),
            details=[
                "A fastboot / fastbootd device is required.",
                "The phone may show its own confirmation screen.",
                "Relocking with modified firmware can prevent the phone from booting."
                if relock else "Unlocking erases data on most devices.",
            ],
        ):
            return
        fb = self.app.fastboot(self.fb_strip.current_serial())
        self.app.run_task(
            f"Bootloader {action}",
            lambda ctx: unlock_bootloader(ctx, fb, relock=relock),
        )

    def _read_slot(self) -> None:
        fb = self.app.fastboot(self.fb_strip.current_serial())

        def job(ctx):
            result = getvar(ctx, fb, "current-slot")
            value = result.value("current-slot")
            if not value:
                ctx.warn("The device did not report current-slot.")
                return ""
            ctx.ok(f"Active slot: {value.upper()}")
            return value

        def done(record):
            value = self.app.last_result
            self.slot_label.setText(value.upper() if value else "Not reported")

        self.app.run_task("Read active slot", job, on_done=done, record=False)

    def _set_slot(self) -> None:
        slot = self.slot_combo.currentData() or "a"
        if not ConfirmDialog.ask(
            self, "Set active slot",
            f"Make slot {slot.upper()} the active boot slot?",
            "Set slot", danger=False,
            details=["This is verified with 'fastboot getvar current-slot' afterwards."],
        ):
            return
        fb = self.app.fastboot(self.fb_strip.current_serial())
        self.slot_label.setText(f"Requested {slot.upper()} - reading back...")

        def job(ctx):
            set_active_slot(ctx, fb, slot)
            result = getvar(ctx, fb, "current-slot")
            return result.value("current-slot")

        def done(record):
            value = self.app.last_result
            if record.success and value:
                self.slot_label.setText(value.upper())
            elif record.success:
                self.slot_label.setText("Set - not reported by device")

        self.app.run_task("Set active slot", job, on_done=done)

    def _detect(self) -> None:
        adb = self.app.adb()
        fb = self.app.fastboot()

        def job(ctx):
            adb_devices = operations.list_adb_devices(ctx, adb)
            fb_devices = operations.list_fastboot_devices(ctx, fb)
            return adb_devices, fb_devices

        self.app.run_task("Detect devices", job, record=False)

    def _reboot_bootloader(self) -> None:
        adb = self.app.adb(self.adb_strip.current_serial())
        fb = self.app.fastboot(self.fb_strip.current_serial())
        method = self._method()
        if not ConfirmDialog.ask(
            self, "Reboot to bootloader",
            "Reboot the phone into the bootloader now?",
            "Reboot", danger=False,
            details=["The tool will wait for the fastboot device to appear."],
        ):
            return
        self.app.run_task(
            "Reboot to bootloader",
            lambda ctx: self._bootloader_job(ctx, adb, fb, method),
        )

    @staticmethod
    def _bootloader_job(ctx, adb, fb, method) -> None:
        serial = ensure_bootloader(ctx, adb, fb, method)
        ctx.ok(f"Bootloader ready: {serial}")

    # -- restore recents -------------------------------------------------
    def on_show(self) -> None:
        recent = self.app.settings.get("recent", default={}) or {}
        for field, key in (
            (self.vbmeta, "vbmeta"),
            (self.empty_image, "empty_image"),
            (self.system_image, "system_image"),
        ):
            if not field.path() and recent.get(key):
                field.set_path(recent[key])
