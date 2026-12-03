"""Fastboot Tools page."""

from __future__ import annotations

import shlex

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from core import operations
from core.fastboot import Fastboot, GetvarResult
from ui.widgets import (
    Card, ConfirmDialog, DataTable, DeviceStrip, FileField, Page, ReflowGrid,
    make_button,
)


class FastbootPage(Page):
    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self._getvar: GetvarResult | None = None

        header = QHBoxLayout()
        self.strip = DeviceStrip("Fastboot device", "fastboot", compact=True)
        self.strip.refresh_requested.connect(app.refresh_devices)
        self.strip.serial_changed.connect(self._serial_changed)
        header.addWidget(self.strip, 1)
        self.add_layout(header)

        self.banner = QLabel("No fastboot device.")
        self.banner.setObjectName("Muted")
        self.banner.setWordWrap(True)
        self.add(self.banner)

        grid = ReflowGrid()
        grid.setSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        # -- actions -----------------------------------------------------
        actions = Card("Device actions", "Fastboot detection and reboot targets.", "fastboot")
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        devices = make_button("Devices", "secondary", "list")
        devices.clicked.connect(self._list_devices)
        row1.addWidget(devices)
        for label, target, icon_name in (
            ("Reboot system", "", "play"),
            ("Bootloader", "bootloader", "fastboot"),
            ("Recovery", "recovery", "shield"),
        ):
            button = make_button(label, "secondary", icon_name)
            button.clicked.connect(lambda _=False, t=target, l=label: self._reboot(t, l))
            row1.addWidget(button)
        row1.addStretch(1)
        actions.add_layout(row1)
        grid.addWidget(actions, 0, 0)

        # -- flash -------------------------------------------------------
        flash = Card("Flash image", "Write an image to a partition.", "chip")
        partition_row = QHBoxLayout()
        partition_row.setSpacing(8)
        partition_row.addWidget(QLabel("Partition"))
        self.partition = QComboBox()
        self.partition.setEditable(True)
        self.partition.addItems([
            "boot", "init_boot", "recovery", "vbmeta", "vendor_boot", "dtbo",
            "system", "product", "system_ext", "vendor", "super", "userdata",
        ])
        partition_row.addWidget(self.partition, 1)
        flash.add_layout(partition_row)
        self.image_field = FileField("Image file", "file",
                                     "Disk images (*.img *.bin);;All files (*.*)")
        flash.add(self.image_field)
        flash_row = QHBoxLayout()
        flash_row.addStretch(1)
        boot_shortcut = make_button("Flash boot", "secondary", "fastboot")
        boot_shortcut.setToolTip("Set the partition to boot and select an image")
        boot_shortcut.clicked.connect(lambda: self.partition.setCurrentText("boot"))
        flash_row.addWidget(boot_shortcut)
        flash_button = make_button("Flash image", "primary", "download")
        flash_button.clicked.connect(self._flash)
        flash_row.addWidget(flash_button)
        flash.add_layout(flash_row)
        grid.addWidget(flash, 0, 1)

        # -- erase / raw -------------------------------------------------
        tools = Card("Erase & raw commands", "Powerful actions with a confirmation gate.", "utilities")
        erase_row = QHBoxLayout()
        erase_row.setSpacing(8)
        self.erase_partition = QComboBox()
        self.erase_partition.setEditable(True)
        self.erase_partition.addItems(["userdata", "cache", "metadata", "misc", "boot"])
        erase_row.addWidget(self.erase_partition, 1)
        erase = make_button("Erase partition", "danger", "trash")
        erase.clicked.connect(self._erase)
        erase_row.addWidget(erase)
        tools.add_layout(erase_row)

        self.raw_edit = QLineEdit()
        self.raw_edit.setPlaceholderText("fastboot arguments, e.g. getvar all   /   oem device-info")
        self.raw_edit.returnPressed.connect(self._raw)
        raw_row = QHBoxLayout()
        raw_row.setSpacing(8)
        raw_row.addWidget(self.raw_edit, 1)
        raw_button = make_button("Run", "secondary", "play")
        raw_button.clicked.connect(self._raw)
        raw_row.addWidget(raw_button)
        tools.add_layout(raw_row)
        grid.addWidget(tools, 1, 0)

        # -- getvar ------------------------------------------------------
        getvar = Card("GETVAR information", "Live variables reported by the bootloader.", "info")
        getvar_row = QHBoxLayout()
        getvar_row.addStretch(1)
        refresh = make_button("Read variables", "primary", "refresh")
        refresh.clicked.connect(self._read_getvar)
        self.getvar_slot = QLabel("-")
        self.getvar_slot.setObjectName("Muted")
        getvar_row.addWidget(QLabel("Current slot:"))
        getvar_row.addWidget(self.getvar_slot)
        getvar_row.addSpacing(8)
        getvar_row.addWidget(refresh)
        getvar.add_layout(getvar_row)
        self.getvar_table = DataTable(("Property", "Value", "Status"))
        self.getvar_table.setMinimumHeight(250)
        getvar.add(self.getvar_table)
        self.getvar_note = QLabel("")
        self.getvar_note.setObjectName("Tiny")
        self.getvar_note.setWordWrap(True)
        getvar.add(self.getvar_note)
        grid.addWidget(getvar, 1, 1, 2, 1)

        self.add(grid)
        self.add_stretch()

    # -- helpers ---------------------------------------------------------
    def _serial_changed(self, serial: str) -> None:
        self.app.selected_fastboot = serial or None

    def _fastboot(self) -> Fastboot:
        return self.app.fastboot(self.strip.current_serial())

    def _need_device(self) -> bool:
        if not self._fastboot().serial:
            self.app.toast("Select a fastboot device first.", "warn")
            return False
        return True

    def _run(self, name: str, function, on_done=None, record: bool = True) -> None:
        if not self._need_device():
            return
        fb = self._fastboot()

        def job(ctx):
            return function(ctx, fb)

        self.app.run_task(name, job, on_done=on_done, record=record)

    # -- snapshot --------------------------------------------------------
    def on_snapshot(self, snapshot) -> None:
        devices = [(d.serial, d.label) for d in snapshot.fastboot_devices]
        if not snapshot.fastboot_available:
            state, tone = "fastboot.exe missing", "error"
            self.banner.setText("fastboot.exe not found.")
        elif not devices:
            state, tone = "No device", "muted"
            self.banner.setText("No fastboot device.")
        else:
            state, tone = "Connected", "ok"
            self.banner.setText("Fastboot device ready.")
        self.strip.set_devices(devices, state, tone)

        serials = [serial for serial, _label in devices]
        desired = self.app.selected_fastboot if self.app.selected_fastboot in serials else (
            serials[0] if serials else ""
        )
        if desired:
            self.strip.select(desired)
            self.app.selected_fastboot = desired
        else:
            self.app.selected_fastboot = None

    # -- actions ---------------------------------------------------------
    def _list_devices(self) -> None:
        fb = self.app.fastboot(self.strip.current_serial())
        self.app.run_task(
            "Fastboot devices",
            lambda ctx: operations.list_fastboot_devices(ctx, fb),
            record=False,
        )

    def _reboot(self, target: str, label: str) -> None:
        if not self._need_device():
            return
        fb = self._fastboot()
        self.app.run_task(label, lambda ctx: operations.fastboot_reboot(ctx, fb, target))

    def _flash(self) -> None:
        if not self._need_device():
            return
        partition = self.partition.currentText().strip()
        image = self.image_field.path()
        if not partition or not image:
            self.app.toast("Choose a partition and an image file.", "warn")
            return
        if not ConfirmDialog.ask(
            self, "Flash partition",
            f"Flash this image to '{partition}'?",
            "Flash",
            details=[
                f"Image: {image}",
                "Writing the wrong partition can make the device unbootable.",
            ],
        ):
            return
        fb = self._fastboot()
        self.app.run_task(
            f"Flash {partition}",
            lambda ctx: operations.fastboot_flash(ctx, fb, partition, image),
        )

    def _erase(self) -> None:
        if not self._need_device():
            return
        partition = self.erase_partition.currentText().strip()
        if not partition:
            return
        if not ConfirmDialog.ask(
            self, "Erase partition",
            f"Erase '{partition}' on the connected device?",
            "Erase",
            details=["Erasing a critical partition can make the device unbootable.",
                     "This is a destructive operation and is written to the logs."],
        ):
            return
        fb = self._fastboot()
        self.app.run_task(
            f"Erase {partition}",
            lambda ctx: operations.fastboot_erase(ctx, fb, partition),
        )

    def _raw(self) -> None:
        if not self._need_device():
            return
        text = self.raw_edit.text().strip()
        if not text:
            return
        try:
            arguments = shlex.split(text, posix=True)
        except ValueError as exc:
            self.app.toast(f"Invalid command: {exc}", "error")
            return
        if not arguments:
            return
        destructive = arguments[0].lower() in {
            "flash", "erase", "format", "flashing", "set_active", "oem", "reboot",
        }
        if destructive:
            if not ConfirmDialog.ask(
                self, "Run fastboot command",
                f"Run this fastboot command against the selected device?\n\nfastboot {' '.join(arguments)}",
                "Run command", danger=True,
                details=["This command was typed manually and is not part of a guided flow."],
            ):
                return
        fb = self._fastboot()

        def job(ctx):
            ctx.step(f"fastboot {' '.join(arguments)}")
            ctx.run(fb.args(*arguments), timeout=900)

        self.app.run_task("Fastboot command", job)

    def _read_getvar(self) -> None:
        def done(record):
            result = self.app.last_result
            if result is None:
                return
            self._getvar = result
            rows: list[tuple[str, str, str]] = []
            for label, value, supported in result.display_rows():
                rows.append((label, value, "Reported" if supported else "Not supported"))
            self.getvar_table.set_rows(rows)
            for index, (_, _, supported) in enumerate(result.display_rows()):
                item = self.getvar_table.item(index, 2)
                if item is not None:
                    item.setForeground(QColor("#FFFFFF" if supported else "#BDBDBD"))
            slot = result.value("current-slot")
            self.getvar_slot.setText(slot or "-")
            self.getvar_note.setText(
                f"{len(result.values)} variables reported, {len(result.failed)} unsupported."
                if result.values else "The device did not report any variables."
            )

        self._run("Fastboot getvar", operations.fastboot_getvar, done, record=False)
