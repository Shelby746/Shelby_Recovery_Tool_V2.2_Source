"""Transsion debloat page.

Uses the same pm uninstall and cmd package install-existing calls as the batch file."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import transsion
from core.packages import AIO_COUNT, ALL_ENTRIES, SAFE_COUNT, TOTAL_COUNT
from core.transsion import ScanResult
from ui.widgets import (
    Card, ConfirmDialog, DataTable, DeviceStrip, Page, Pill, make_button,
)


class TranssionPage(Page):
    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self.scan_result: ScanResult | None = None
        self._row_packages: list[str] = []

        header = QHBoxLayout()
        self.strip = DeviceStrip("ADB device", "adb", compact=True)
        self.strip.refresh_requested.connect(app.refresh_devices)
        self.strip.serial_changed.connect(self._serial_changed)
        header.addWidget(self.strip, 1)
        self.add_layout(header)

        self.banner = QLabel("No device.")
        self.banner.setObjectName("Muted")
        self.banner.setWordWrap(True)
        self.add(self.banner)

        # -- overview ----------------------------------------------------
        overview = Card(
            "Debloat list",
            f"{TOTAL_COUNT} packages from the batch list - {SAFE_COUNT} safe, {AIO_COUNT} all-in-one.",
            "transsion",
        )
        stats = QHBoxLayout()
        stats.setSpacing(8)
        self.safe_pill = Pill(f"Safe 0/{SAFE_COUNT}", "muted")
        self.aio_pill = Pill(f"All-in-one 0/{AIO_COUNT}", "muted")
        self.scanned_pill = Pill("Not scanned", "muted")
        stats.addWidget(self.safe_pill)
        stats.addWidget(self.aio_pill)
        stats.addWidget(self.scanned_pill)
        stats.addStretch(1)
        self.scan_button = make_button("Scan device", "primary", "refresh")
        self.scan_button.clicked.connect(self._scan)
        stats.addWidget(self.scan_button)
        overview.add_layout(stats)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by package or category")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.search, 1)
        self.state_filter = QComboBox()
        for label, value in (
            ("All states", "all"),
            ("Installed", "installed"),
            ("Removed", "removed"),
            ("Disabled", "disabled"),
            ("Not on device", "absent"),
        ):
            self.state_filter.addItem(label, value)
        self.state_filter.currentIndexChanged.connect(self._apply_filter)
        filter_row.addWidget(self.state_filter)
        overview.add_layout(filter_row)

        select_row = QHBoxLayout()
        select_row.setSpacing(8)
        for label, mode in (
            ("Select safe installed", "safe"),
            ("Select all installed", "installed"),
            ("Select visible", "visible"),
            ("Clear", "clear"),
        ):
            button = make_button(label, "small")
            button.clicked.connect(lambda _=False, m=mode: self._select(mode))
            select_row.addWidget(button)
        select_row.addStretch(1)
        self.selected_label = QLabel("0 selected")
        self.selected_label.setObjectName("Tiny")
        select_row.addWidget(self.selected_label)
        overview.add_layout(select_row)
        self.add(overview)

        # -- table -------------------------------------------------------
        table_card = Card(
            "Packages",
            "Tick the entries you want to act on. The state column is read live, never guessed.",
            "list",
        )
        self.table = DataTable(("", "Package", "Category", "Type", "State"), stretch_column=1)
        self.table.setMinimumHeight(380)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 38)
        self.table.itemChanged.connect(self._item_changed)
        table_card.add(self.table)
        self.table_note = QLabel("")
        self.table_note.setObjectName("Tiny")
        self.table_note.setWordWrap(True)
        table_card.add(self.table_note)
        self.add(table_card)

        # -- actions -----------------------------------------------------
        actions = Card(
            "Actions",
            "Remove keeps app data (-k). Restore reinstalls for user 0.",
            "trash",
        )
        action_grid = QGridLayout()
        action_grid.setSpacing(8)
        remove = make_button("Remove selected", "danger", "trash")
        remove.clicked.connect(lambda: self._act("remove"))
        restore = make_button("Restore selected", "secondary", "refresh")
        restore.clicked.connect(lambda: self._act("restore"))
        disable = make_button("Disable selected", "secondary", "lock")
        disable.clicked.connect(lambda: self._act("disable"))
        enable = make_button("Enable selected", "secondary", "unlock")
        enable.clicked.connect(lambda: self._act("enable"))
        action_grid.addWidget(remove, 0, 0)
        action_grid.addWidget(restore, 0, 1)
        action_grid.addWidget(disable, 1, 0)
        action_grid.addWidget(enable, 1, 1)
        actions.add_layout(action_grid)
        self.add(actions)
        self.add_stretch()

        self._fill_table()
        self._update_counts()

    # -- state -----------------------------------------------------------
    def _serial_changed(self, serial: str) -> None:
        self.app.selected_adb = serial or None

    def _adb(self):
        return self.app.adb(self.strip.current_serial())

    def _need_device(self) -> bool:
        if not self._adb().serial:
            self.app.toast("Select an ADB device first.", "warn")
            return False
        return True

    def _package_state(self, package: str) -> tuple[str, str]:
        result = self.scan_result
        if result is None:
            return "Not scanned", "#6E6E6E"
        if package in result.disabled:
            return "Disabled", "#BDBDBD"
        if package in result.installed:
            return "Installed", "#FFFFFF"
        if package in result.known:
            return "Removed (user 0)", "#FFFFFF"
        return "Not on device", "#6E6E6E"

    def _fill_table(self) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(ALL_ENTRIES))
        self._row_packages = []
        for row, entry in enumerate(ALL_ENTRIES):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            check.setCheckState(Qt.Unchecked)
            check.setData(Qt.UserRole, entry.package)
            self.table.setItem(row, 0, check)

            package_item = QTableWidgetItem(entry.package)
            self.table.setItem(row, 1, package_item)
            self.table.setItem(row, 2, QTableWidgetItem(entry.category))
            self.table.setItem(row, 3, QTableWidgetItem(entry.tag_label))
            state, color = self._package_state(entry.package)
            state_item = QTableWidgetItem(state)
            state_item.setForeground(QColor(color))
            self.table.setItem(row, 4, state_item)
            self._row_packages.append(entry.package)
        self.table.blockSignals(False)
        self._apply_filter()
        self._update_counts()

    def _apply_filter(self) -> None:
        needle = self.search.text().strip().lower()
        wanted = self.state_filter.currentData() or "all"
        visible = 0
        for row in range(self.table.rowCount()):
            package = self._row_packages[row] if row < len(self._row_packages) else ""
            entry = next((e for e in ALL_ENTRIES if e.package == package), None)
            text = f"{package} {entry.category if entry else ''}".lower()
            state_item = self.table.item(row, 4)
            state = state_item.text() if state_item else ""
            state_ok = (
                wanted == "all"
                or (wanted == "installed" and state == "Installed")
                or (wanted == "removed" and state.startswith("Removed"))
                or (wanted == "disabled" and state == "Disabled")
                or (wanted == "absent" and state == "Not on device")
            )
            show = (not needle or needle in text) and state_ok
            self.table.setRowHidden(row, not show)
            if show:
                visible += 1
        self.table_note.setText(
            f"{visible} of {self.table.rowCount()} entries shown. "
            "The table is not sortable so tick states stay attached to their rows."
        )

    def _update_counts(self) -> None:
        result = self.scan_result
        if result is None:
            self.safe_pill.set_state(f"Safe 0/{SAFE_COUNT}", "muted")
            self.aio_pill.set_state(f"All-in-one 0/{AIO_COUNT}", "muted")
            self.scanned_pill.set_state("Not scanned", "muted")
        else:
            self.safe_pill.set_state(f"Safe {result.safe_installed}/{SAFE_COUNT}", "ok")
            self.aio_pill.set_state(f"All-in-one {result.all_installed}/{AIO_COUNT}", "warn")
            self.scanned_pill.set_state(
                f"{result.listed_installed} installed", "info"
            )
        self._update_selected()

    def _update_selected(self) -> None:
        self.selected_label.setText(f"{len(self._checked())} selected")

    def _item_changed(self, _item) -> None:
        self._update_selected()

    def _checked(self) -> list[str]:
        packages = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.Checked:
                packages.append(item.data(Qt.UserRole))
        return packages

    def _select(self, mode: str) -> None:
        self.table.blockSignals(True)
        result = self.scan_result
        for row, package in enumerate(self._row_packages):
            item = self.table.item(row, 0)
            if item is None:
                continue
            hidden = self.table.isRowHidden(row)
            if mode == "clear":
                item.setCheckState(Qt.Unchecked)
            elif mode == "visible" and not hidden:
                item.setCheckState(Qt.Checked)
            elif mode == "safe" and result and package in result.installed:
                from core.packages import SAFE_PACKAGES

                if package in SAFE_PACKAGES:
                    item.setCheckState(Qt.Checked)
            elif mode == "installed" and result and package in result.installed:
                item.setCheckState(Qt.Checked)
        self.table.blockSignals(False)
        self._update_selected()

    # -- scan ------------------------------------------------------------
    def _scan(self) -> None:
        if not self._need_device():
            return
        adb = self._adb()
        self.scanned_pill.set_state("Scanning", "accent")

        def job(ctx):
            return transsion.scan(ctx, adb)

        def done(record):
            if not record.success:
                self.scanned_pill.set_state("Scan failed", "error")
                return
            self.scan_result = self.app.last_result
            self._fill_table()
            if self.scan_result is not None:
                self.scanned_pill.set_state(
                    f"{self.scan_result.listed_installed} installed", "ok"
                )
                self.app.toast(
                    f"Package list read: {self.scan_result.listed_installed} installed.",
                    "ok",
                )

        self.app.run_task("Scan Transsion packages", job, on_done=done, record=False)

    # -- actions ---------------------------------------------------------
    def _act(self, kind: str) -> None:
        if not self._need_device():
            return
        packages = self._checked()
        if not packages:
            self.app.toast("Tick at least one package first.", "warn")
            return

        labels = {
            "remove": ("Remove packages", "Remove", transsion.remove_packages),
            "restore": ("Restore packages", "Restore", transsion.restore_packages),
            "disable": ("Disable packages", "Disable", transsion.disable_packages),
            "enable": ("Enable packages", "Enable", transsion.enable_packages),
        }
        title, verb, function = labels[kind]
        details = [", ".join(packages[:6]) + (" ..." if len(packages) > 6 else "")]
        if kind == "remove":
            details.append("Runs 'pm uninstall -k --user 0' for every ticked package.")
        elif kind == "restore":
            details.append("Runs 'cmd package install-existing --user 0'.")
        if kind in {"remove", "disable"} and not ConfirmDialog.ask(
            self, title,
            f"{verb} {len(packages)} selected package(s) on the connected device?",
            verb,
            phrase="REMOVE" if kind == "remove" and len(packages) > 10 else None,
            details=details,
        ):
            return
        adb = self._adb()

        def job(ctx):
            return function(ctx, adb, packages)

        def done(record):
            if record.success:
                result = self.app.last_result
                summary = result.line() if result else "Action finished."
                self.app.toast(summary, "ok")
                QTimer.singleShot(250, self._scan)

        self.app.run_task(title, job, on_done=done)

    # -- snapshot --------------------------------------------------------
    def on_snapshot(self, snapshot) -> None:
        devices = [(d.serial, d.label) for d in snapshot.adb_devices]
        if not snapshot.adb_available:
            state, tone = "adb.exe missing", "error"
            self.banner.setText("adb.exe not found.")
        elif not devices:
            state, tone = "No device", "muted"
            self.banner.setText("No device.")
        elif any(d.state == "unauthorized" for d in snapshot.adb_devices):
            state, tone = "Unauthorized", "warn"
            self.banner.setText("USB debugging is not authorized.")
        else:
            state, tone = "Connected", "ok"
            self.banner.setText("Device connected.")
        self.strip.set_devices(devices, state, tone)

        serials = [serial for serial, _label in devices]
        desired = self.app.selected_adb if self.app.selected_adb in serials else (
            serials[0] if serials else ""
        )
        if desired:
            self.strip.select(desired)
            self.app.selected_adb = desired
        else:
            self.app.selected_adb = None
