"""MediaTek flash workspace.

Engine calls keep the argument order from the batch file: scatter, read-all, read, write, format and the inspection commands."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QSizePolicy,
    QStackedWidget, QTabBar, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import paths
from core.adb import parse_adb_devices
from core.fastboot import parse_fastboot_devices
from core.flash_engine import (
    MtkOptions, partition_name_ok, validate_image, validate_image_fit,
    validate_options,
)
from core.mediatek import (
    ScatterReport, detect_chipset, format_size, parse_scatter,
    pick_da_for_chip, scan_da_files,
)
from core.utils import open_path
from ui.widgets import (
    ConfirmDialog, DataTable, FileField, Pill, StepList, animate_tabs,
    field_label, make_button,
)

BACKENDS = (("libusb", "libusb"),)


class DaPickerDialog(QDialog):
    """Last-resort chooser when no DA can be matched automatically."""

    def __init__(self, parent: QWidget | None, chip: str, files) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select a Download Agent")
        self.setModal(True)
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Choose the Download Agent")
        title.setObjectName("CardTitle")
        layout.addWidget(title)
        if chip:
            text = (
                f"The package looks like {chip}, but no bundled DA name matches it. "
                "Pick the DA released for this chipset."
            )
        else:
            text = (
                "The chipset could not be read from the package. Pick the DA that "
                "matches the phone."
            )
        message = QLabel(text)
        message.setWordWrap(True)
        layout.addWidget(message)

        self.combo = QComboBox()
        for entry in files:
            self.combo.addItem(entry.label, str(entry.path))
        if chip:
            for index in range(self.combo.count()):
                data = self.combo.itemData(index) or ""
                if chip.lower() in Path(data).name.lower():
                    self.combo.setCurrentIndex(index)
                    break
        layout.addWidget(self.combo)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = make_button("Cancel", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        choose = make_button("Use this DA", "primary", "check")
        choose.clicked.connect(self.accept)
        buttons.addWidget(choose)
        layout.addLayout(buttons)

    @staticmethod
    def ask(parent: QWidget | None, chip: str, files) -> str | None:
        if not files:
            return None
        dialog = DaPickerDialog(parent, chip, files)
        if dialog.exec() != QDialog.Accepted:
            return None
        return dialog.combo.currentData()


class FlashPage(QWidget):
    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self.report: ScatterReport | None = None
        self._table_partitions: list[str] = []
        self._custom_partitions: list[str] = []
        self._partition_files: dict[str, Path] = {}
        self._checked: dict[str, bool] = {}
        self._scatter_timer = QTimer(self)
        self._scatter_timer.setSingleShot(True)
        self._scatter_timer.setInterval(350)
        self._scatter_timer.timeout.connect(self._load_scatter)

        self.setObjectName("FlashPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- package configuration ----------------------------------------
        config = QFrame()
        config.setObjectName("FlashConfig")
        grid = QGridLayout(config)
        grid.setContentsMargins(0, 8, 0, 8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)

        self.scatter_field = FileField(
            "Firmware", "file", "Scatter files (*.xml);;All files (*.*)",
            "Select the scatter XML from the firmware package",
            inline_label=True,
        )
        self.scatter_field.changed.connect(lambda _: self._scatter_timer.start())
        grid.addWidget(self.scatter_field, 0, 0, 1, 2)

        self.da_field = FileField(
            "DA file", "file",
            "Download Agent files (*.bin);;All files (*.*)",
            "Path to the Download Agent used for this chipset",
            compact=True,
        )
        self.da_field.changed.connect(lambda _: self._refresh_da_prompt())

        self.auth_field = FileField(
            "Auth file", "file", "Auth files (*.auth *.bin);;All files (*.*)",
            "Required for DAA / SLA protected devices",
            compact=True,
        )
        self.auth_field.changed.connect(self._auth_file_changed)

        self.preloader_field = FileField(
            "Preloader", "file", "Preloader files (*.bin);;All files (*.*)",
            "Required for XFlash devices in bootrom mode",
            compact=True,
        )

        self.backup_folder = FileField(
            "Backup folder", "dir", "All files (*.*)",
            "Folder that receives read-partition images",
            inline_label=True,
        )

        # Auth, preloader and DA always sit under Firmware, on every tab.
        setup_row = QWidget()
        setup_row.setObjectName("FlashSetupRow")
        setup_layout = QHBoxLayout(setup_row)
        setup_layout.setContentsMargins(0, 0, 0, 0)
        setup_layout.setSpacing(8)
        setup_layout.addWidget(self.auth_field, 1)
        setup_layout.addWidget(self.preloader_field, 1)
        setup_layout.addWidget(self.da_field, 1)
        grid.addWidget(setup_row, 1, 0, 1, 2)

        mode_row = QWidget()
        mode_row.setObjectName("FlashModeRow")
        mode_row.setFixedHeight(34)
        mode_layout = QHBoxLayout(mode_row)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.setSpacing(8)
        mode_layout.addWidget(field_label("MTK flash mode"), 0, Qt.AlignVCenter)

        self.backend_combo = QComboBox()
        self.backend_combo.setObjectName("FlashMode")
        self.backend_combo.setFixedWidth(132)
        self.backend_combo.setFixedHeight(30)
        for label, value in BACKENDS:
            self.backend_combo.addItem(label, value)
        self.backend_combo.setToolTip("MediaTek engine USB backend (libusb only)")
        mode_layout.addWidget(self.backend_combo)

        self.engine_state = Pill("Engine unknown", "muted")
        self.engine_state.setFixedHeight(26)
        mode_layout.addWidget(self.engine_state)
        self.setup_state = Pill("DA required", "warn")
        self.setup_state.setFixedHeight(26)
        mode_layout.addWidget(self.setup_state)
        mode_layout.addStretch(1)

        self.open_folder_button = make_button("", "secondary", "folder")
        self.open_folder_button.setObjectName("ShellIcon")
        self.open_folder_button.setFixedSize(34, 34)
        self.open_folder_button.setToolTip("Open the firmware folder in Explorer")
        self.open_folder_button.clicked.connect(self._open_firmware_folder)
        mode_layout.addWidget(self.open_folder_button)

        validate_button = make_button("Validate", "secondary", "check")
        validate_button.setFixedHeight(34)
        validate_button.setToolTip("Validate the scatter, DA, auth and engine")
        validate_button.clicked.connect(self._validate_clicked)
        mode_layout.addWidget(validate_button)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addWidget(config)

        # -- status strip -------------------------------------------------
        status = QFrame()
        status.setObjectName("FlashStatus")
        status.setFixedHeight(24)
        status_row = QHBoxLayout(status)
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)

        self.scatter_summary = QLabel("No scatter file loaded.")
        self.scatter_summary.setObjectName("FlashStatusText")
        self.scatter_summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        status_row.addWidget(self.scatter_summary, 1)

        self.scatter_state = Pill("No package", "muted")
        status_row.addWidget(self.scatter_state)
        root.addWidget(status)

        self.package_note = QLabel("")
        self.package_note.setParent(self)
        self.package_note.setVisible(False)

        # -- partition table and its actions -------------------------------
        self.content_stack = QStackedWidget()
        self.content_stack.setObjectName("FlashContent")

        table_page = QFrame()
        table_page.setObjectName("FlashTablePage")
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)

        self.partition_table = DataTable(
            ("", "Partition", "File Size", "File Location"), stretch_column=3
        )
        self.partition_table.setObjectName("PartitionTable")
        self.partition_table.setToolTip(
            "Double-click a row to attach an image for that partition"
        )
        self.partition_table.itemChanged.connect(self._table_item_changed)
        self.partition_table.cellDoubleClicked.connect(self._table_double_clicked)
        table_header = self.partition_table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        table_header.setSectionResizeMode(1, QHeaderView.Interactive)
        table_header.setSectionResizeMode(2, QHeaderView.Interactive)
        self.partition_table.setColumnWidth(1, 250)
        self.partition_table.setColumnWidth(2, 120)
        for column in range(self.partition_table.columnCount()):
            header_item = self.partition_table.horizontalHeaderItem(column)
            if header_item is not None:
                align = Qt.AlignRight if column == 2 else Qt.AlignLeft
                header_item.setTextAlignment(align | Qt.AlignVCenter)
        table_layout.addWidget(self.partition_table, 1)

        row_tools = QFrame()
        row_tools.setObjectName("FlashRowTools")
        row_tools.setFixedHeight(40)
        tools = QHBoxLayout(row_tools)
        tools.setContentsMargins(0, 4, 0, 4)
        tools.setSpacing(8)

        self.only_download = QCheckBox("Only downloads")
        self.only_download.setToolTip(
            "Hide metadata partitions (pgpt, nvdata, protect...) and show "
            "only the partitions the scatter marks as downloadable"
        )
        self.only_download.toggled.connect(lambda _: self._fill_table())
        tools.addWidget(self.only_download)

        custom = make_button("Custom partition", "secondary", "plus")
        custom.setFixedHeight(28)
        custom.setToolTip("Add a partition name that is not listed in the scatter file")
        custom.clicked.connect(self._add_custom_partition)
        tools.addWidget(custom)
        tools.addStretch(1)

        read_selected = make_button("Read", "secondary", "download")
        read_selected.setFixedHeight(28)
        read_selected.setToolTip("Read every ticked partition into the backup folder")
        read_selected.clicked.connect(self._read_selected)
        tools.addWidget(read_selected)

        write_selected = make_button("Write", "secondary", "upload")
        write_selected.setFixedHeight(28)
        write_selected.setToolTip("Write the image attached to every ticked partition")
        write_selected.clicked.connect(self._write_selected)
        tools.addWidget(write_selected)

        erase_selected = make_button("Erase", "secondary", "trash")
        erase_selected.setFixedHeight(28)
        erase_selected.setToolTip("Erase every ticked partition")
        erase_selected.clicked.connect(self._erase_selected)
        tools.addWidget(erase_selected)

        table_layout.addWidget(row_tools)
        self.content_stack.addWidget(table_page)

        # -- service tab ---------------------------------------------------
        self.advanced = QFrame()
        self.advanced.setObjectName("FlashAdvanced")
        drawer = QVBoxLayout(self.advanced)
        drawer.setContentsMargins(0, 10, 0, 10)
        drawer.setSpacing(8)

        setup_grid = QGridLayout()
        setup_grid.setHorizontalSpacing(10)
        setup_grid.setVerticalSpacing(8)
        self.backup_folder.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        setup_grid.addWidget(self.backup_folder, 0, 0, 1, 2)
        setup_grid.setColumnStretch(0, 1)
        setup_grid.setColumnStretch(1, 1)
        drawer.addLayout(setup_grid)
        drawer.addWidget(mode_row)

        rule = QFrame()
        rule.setObjectName("ShelbySettingRule")
        drawer.addWidget(rule)

        utility_grid = QGridLayout()
        utility_grid.setHorizontalSpacing(8)
        utility_grid.setVerticalSpacing(8)

        for index, (label, icon_name, builder) in enumerate((
            ("Check partitions", "list", lambda o: o.pgpt()),
            ("Storage info", "drive", lambda o: o.storage_info()),
            ("Device keys", "lock", lambda o: o.keys()),
        )):
            button = make_button(label, "secondary", icon_name)
            button.setMinimumHeight(34)
            button.clicked.connect(
                lambda _=False, l=label, b=builder: self._run_engine(l, b, timeout=300)
            )
            utility_grid.addWidget(button, 0, index)

        read_slot = make_button("Read active slot", "secondary", "refresh")
        read_slot.setMinimumHeight(34)
        read_slot.clicked.connect(
            lambda: self._run_engine("Read active slot",
                                     lambda o: o.get_active_slot(), timeout=300)
        )
        utility_grid.addWidget(read_slot, 1, 0)

        self.slot_combo = QComboBox()
        self.slot_combo.addItem("Slot A", "a")
        self.slot_combo.addItem("Slot B", "b")
        self.slot_combo.setMinimumHeight(34)
        utility_grid.addWidget(self.slot_combo, 1, 1)

        set_slot = make_button("Set active slot", "secondary", "check")
        set_slot.setMinimumHeight(34)
        set_slot.clicked.connect(self._set_slot)
        utility_grid.addWidget(set_slot, 1, 2)

        self.reboot_combo = QComboBox()
        for label, value in (
            ("Normal boot", ""),
            ("Home screen", "home-screen"),
            ("Fastboot", "fastboot"),
            ("Meta mode", "meta"),
            ("Test mode", "test"),
        ):
            self.reboot_combo.addItem(label, value)
        self.reboot_combo.setCurrentIndex(1)
        self.reboot_combo.setMinimumHeight(34)
        self.reboot_combo.setToolTip(
            "Meta and Test modes are available on XML-protocol devices only; "
            "other devices fall back to a normal reboot."
        )
        utility_grid.addWidget(self.reboot_combo, 2, 0)

        reboot = make_button("Reboot device", "secondary", "power")
        reboot.setMinimumHeight(34)
        reboot.clicked.connect(self._reboot)
        utility_grid.addWidget(reboot, 2, 1)

        backup_all = make_button("Backup all partitions", "secondary", "download")
        backup_all.setMinimumHeight(34)
        backup_all.setToolTip("Save every partition except userdata to the backup folder")
        backup_all.clicked.connect(self._read_all)
        utility_grid.addWidget(backup_all, 2, 2)

        for column in range(3):
            utility_grid.setColumnStretch(column, 1)
        for row in range(3):
            utility_grid.setRowStretch(row, 1)
        drawer.addLayout(utility_grid)

        link_note = QLabel(
            "ADB / Fastboot link check. A MediaTek BROM or preloader device is "
            "normal to be absent here - the engine attaches directly on FLASH."
        )
        link_note.setObjectName("FlashStatusText")
        link_note.setWordWrap(True)
        drawer.addWidget(link_note)

        link_row = QHBoxLayout()
        link_row.setSpacing(8)
        check_link = make_button("Check USB link", "secondary", "search")
        check_link.setMinimumHeight(34)
        check_link.setToolTip(
            "Run adb devices, fastboot devices and a Windows USB scan"
        )
        check_link.clicked.connect(self._check_usb_link)
        link_row.addWidget(check_link, 1)
        restart_adb = make_button("Restart ADB", "secondary", "refresh")
        restart_adb.setMinimumHeight(34)
        restart_adb.setToolTip("Kill and restart the bundled ADB server")
        restart_adb.clicked.connect(self._restart_adb)
        link_row.addWidget(restart_adb, 1)
        drawer.addLayout(link_row)
        self.content_stack.addWidget(self.advanced)

        # -- anticrack / trigger tab --------------------------------------
        self.auth_page = QFrame()
        self.auth_page.setObjectName("FlashAdvanced")
        auth_layout = QVBoxLayout(self.auth_page)
        auth_layout.setContentsMargins(0, 10, 0, 10)
        auth_layout.setSpacing(8)

        auth_note = QLabel(
            "A signed DA auth file unlocks DAA / SLA protected chipsets. "
            "Load it, then verify the handshake before flashing."
        )
        auth_note.setObjectName("FlashStatusText")
        auth_note.setWordWrap(True)
        auth_layout.addWidget(auth_note)

        self.auth_file_state = QLabel("Auth file: not selected.")
        self.auth_file_state.setObjectName("FlashStatusText")
        self.auth_file_state.setWordWrap(True)
        auth_layout.addWidget(self.auth_file_state)
        auth_grid = QGridLayout()
        auth_grid.setHorizontalSpacing(8)
        auth_grid.setVerticalSpacing(8)

        verify_auth = make_button("Verify DA handshake", "secondary", "check")
        verify_auth.setMinimumHeight(34)
        verify_auth.setToolTip("Read the partition table to prove the DA accepted the auth file")
        verify_auth.clicked.connect(self._verify_handshake)
        auth_grid.addWidget(verify_auth, 0, 0)

        auth_keys = make_button("Device keys", "secondary", "lock")
        auth_keys.setMinimumHeight(34)
        auth_keys.setToolTip("Dump the device keys once the DA is authenticated")
        auth_keys.clicked.connect(self._auth_keys)
        auth_grid.addWidget(auth_keys, 0, 1)
        auth_grid.setColumnStretch(0, 1)
        auth_grid.setColumnStretch(1, 1)
        auth_layout.addLayout(auth_grid)

        self.auth_steps = StepList((
            "Auth file attached",
            "Device reached on BROM / Preloader",
            "DA handshake accepted",
            "Device keys read back",
        ))
        auth_layout.addWidget(self.auth_steps)

        summary_rule = QFrame()
        summary_rule.setObjectName("ShelbySettingRule")
        auth_layout.addWidget(summary_rule)

        self.auth_summary = QLabel("Load a scatter package to see the session details.")
        self.auth_summary.setObjectName("FlashStatusText")
        self.auth_summary.setWordWrap(True)
        auth_layout.addWidget(self.auth_summary)

        auth_help = QLabel(
            "Trigger P7 and DAA/SLA chipsets refuse the first handshake until the "
            "engine presents a signed auth file. Verify DA handshake reads the "
            "partition table; if it answers, the auth was accepted and flashing "
            "can start."
        )
        auth_help.setObjectName("Tiny")
        auth_help.setWordWrap(True)
        auth_layout.addWidget(auth_help)
        auth_layout.addStretch(1)
        self.content_stack.addWidget(self.auth_page)

        # -- partition manager tab ----------------------------------------
        self.manager_page = QFrame()
        self.manager_page.setObjectName("FlashAdvanced")
        manager_layout = QVBoxLayout(self.manager_page)
        manager_layout.setContentsMargins(0, 8, 0, 8)
        manager_layout.setSpacing(6)
        manager_note = QLabel(
            "Every partition in the loaded scatter file, with region and download flag."
        )
        manager_note.setObjectName("FlashStatusText")
        manager_layout.addWidget(manager_note)
        self.manager_table = DataTable(
            ("Partition", "Size", "Region", "Downloadable"), stretch_column=0
        )
        self.manager_table.setObjectName("PartitionTable")
        manager_header = self.manager_table.horizontalHeader()
        manager_header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2, 3):
            manager_header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.manager_table.setColumnWidth(1, 120)
        self.manager_table.setColumnWidth(2, 120)
        self.manager_table.setColumnWidth(3, 110)
        for column in range(self.manager_table.columnCount()):
            header_item = self.manager_table.horizontalHeaderItem(column)
            if header_item is not None:
                if column == 1:
                    align = Qt.AlignRight
                elif column == 3:
                    align = Qt.AlignHCenter
                else:
                    align = Qt.AlignLeft
                header_item.setTextAlignment(align | Qt.AlignVCenter)
        manager_layout.addWidget(self.manager_table, 1)
        self.content_stack.addWidget(self.manager_page)

        # -- Shelby workspace tabs ---------------------------------------
        tab_row = QFrame()
        tab_row.setObjectName("FlashTabs")
        tab_layout = QHBoxLayout(tab_row)
        tab_layout.setContentsMargins(0, 6, 0, 0)
        tab_layout.setSpacing(0)
        self.tabs = QTabBar()
        self.tabs.setObjectName("WorkspaceTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setFocusPolicy(Qt.NoFocus)
        for title in ("Flash", "Service", "AntiCrack / Trigger P7",
                      "Partition Manager"):
            self.tabs.addTab(title)
        self.tabs.currentChanged.connect(self.content_stack.setCurrentIndex)
        animate_tabs(self.tabs)
        tab_layout.addWidget(self.tabs)
        tab_layout.addStretch(1)
        root.addWidget(tab_row)
        root.addWidget(self.content_stack, 1)

        # -- action bar ---------------------------------------------------
        actions = QFrame()
        actions.setObjectName("FlashActions")
        actions.setFixedHeight(56)
        actions_row = QHBoxLayout(actions)
        actions_row.setContentsMargins(0, 6, 0, 6)
        actions_row.setSpacing(12)

        checks = QVBoxLayout()
        checks.setContentsMargins(0, 0, 0, 0)
        checks.setSpacing(3)
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self._toggle_select_all)
        checks.addWidget(self.select_all)
        self.auto_reboot = QCheckBox("Auto Reboot")
        self.auto_reboot.setToolTip("Reboot the phone when the flash finishes")
        checks.addWidget(self.auto_reboot)
        actions_row.addLayout(checks)

        mode_box = QVBoxLayout()
        mode_box.setContentsMargins(0, 0, 0, 0)
        mode_box.setSpacing(2)
        mode_label = QLabel("Flash Mode")
        mode_label.setObjectName("FieldLabel")
        mode_box.addWidget(mode_label)
        self.flash_mode = QComboBox()
        self.flash_mode.setObjectName("FlashMode")
        self.flash_mode.setFixedHeight(26)
        self.flash_mode.setMinimumWidth(176)
        self.flash_mode.addItem("Firmware Upgrade", "upgrade")
        self.flash_mode.addItem("Download Only", "download")
        self.flash_mode.setToolTip(
            "Firmware Upgrade writes the full scatter package; Download Only "
            "writes the ticked partitions that have an image attached"
        )
        mode_box.addWidget(self.flash_mode)
        actions_row.addLayout(mode_box)

        region_box = QVBoxLayout()
        region_box.setContentsMargins(0, 0, 0, 0)
        region_box.setSpacing(2)
        region_label = QLabel("Region")
        region_label.setObjectName("FieldLabel")
        region_box.addWidget(region_label)
        self.region_combo = QComboBox()
        self.region_combo.setObjectName("FlashMode")
        self.region_combo.setFixedHeight(26)
        self.region_combo.setMinimumWidth(132)
        self.region_combo.addItem("All regions", "")
        self.region_combo.setToolTip("Filter the partition list by storage region")
        self.region_combo.currentIndexChanged.connect(lambda _: self._fill_table())
        region_box.addWidget(self.region_combo)
        actions_row.addLayout(region_box)
        actions_row.addStretch(1)

        self.flash_button = make_button("FLASH", "primary", "bolt")
        self.flash_button.setObjectName("FlashNow")
        self.flash_button.setMinimumWidth(124)
        self.flash_button.setFixedHeight(42)
        self.flash_button.setToolTip(
            "Write every downloadable partition from the scatter package"
        )
        self.flash_button.clicked.connect(self._flash_firmware)
        actions_row.addWidget(self.flash_button)
        root.addWidget(actions)

        self._restore_recent()
        self._refresh_da_prompt()

    # -- layout ----------------------------------------------------------
    def _fill_manager(self) -> None:
        rows = []
        if self.report is not None:
            for part in self.report.partitions:
                rows.append((
                    part.name,
                    part.size_human,
                    part.region or "-",
                    "Yes" if part.needs_image else "No",
                ))
        for name in self._custom_partitions:
            rows.append((name, "custom", "-", "Yes"))
        self.manager_table.blockSignals(True)
        self.manager_table.set_rows(rows)
        self.manager_table.blockSignals(False)
        for index in range(len(rows)):
            self.manager_table.setRowHeight(index, 21)
            size_item = self.manager_table.item(index, 1)
            if size_item is not None:
                size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            flag_item = self.manager_table.item(index, 3)
            if flag_item is not None:
                flag_item.setTextAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

    # -- startup ---------------------------------------------------------
    def _restore_recent(self) -> None:
        recent = self.app.settings.get("recent", default={}) or {}
        self.scatter_field.set_path(recent.get("scatter", ""))
        self.da_field.set_path(recent.get("da_file", ""))
        self.auth_field.set_path(recent.get("auth_file", ""))
        backup = str(recent.get("backup_folder", "") or "")
        if backup and Path(backup).is_dir():
            self.backup_folder.set_path(backup)
        if recent.get("scatter"):
            self._load_scatter(quiet=True)

    def _refresh_da_prompt(self) -> None:
        """Keep the setup pill honest about the package inputs."""
        da_path = self.da_field.path()
        snapshot = getattr(self.app, "snapshot", None)
        engine_ok = bool(getattr(snapshot, "antumbra_available", False))
        if not da_path:
            self.setup_state.set_state("DA required", "warn")
            self.setup_state.setToolTip(
                "Select the Download Agent that matches the chipset"
            )
        elif not Path(da_path).is_file():
            self.setup_state.set_state("DA missing", "error")
            self.setup_state.setToolTip(da_path)
        elif not engine_ok and snapshot is not None:
            self.setup_state.set_state("Engine missing", "error")
            self.setup_state.setToolTip(
                "antumbra.exe was not found in the tools folder"
            )
        else:
            self.setup_state.set_state("DA ready", "ok")
            self.setup_state.setToolTip("Scatter, DA and engine are ready")
        self._refresh_auth_summary()

    def _refresh_auth_summary(self) -> None:
        chip = self._package_chip()
        da_path = self.da_field.path()
        auth_path = self.auth_field.path()
        if not (chip or da_path or self.report):
            self.auth_summary.setText("Load a scatter package to see the session details.")
            return
        parts = [
            f"Chipset: {chip or 'not detected'}",
            f"DA: {Path(da_path).name if da_path else 'not set'}",
            f"Auth: {Path(auth_path).name if auth_path else 'none'}",
        ]
        if self.report is not None:
            parts.append(f"Partitions: {len(self.report.partitions)}")
        self.auth_summary.setText("     ".join(parts))

    def _package_chip(self, report: ScatterReport | None = None) -> str:
        report = report if report is not None else self.report
        names: list[str] = []
        if report is not None:
            names.extend([report.path.name, report.path.parent.name])
        names.append(self.preloader_field.path())
        return detect_chipset(*names)

    def _use_da(self, path: Path, chip: str = "") -> None:
        text = str(path)
        self.da_field.set_path(text)
        self._refresh_da_prompt()
        if text != getattr(self, "_last_auto_da", ""):
            self._last_auto_da = text
            console = getattr(self.app, "console", None)
            if console is not None:
                detail = f" for {chip}" if chip else ""
                console.log("info", f"Download Agent selected{detail}: {path.name}")

    def _auto_fill_da(self, report: ScatterReport | None = None, quiet: bool = True) -> bool:
        """Fill an empty DA field from the bundled library when possible."""
        current = self.da_field.path()
        if current and Path(current).is_file():
            return True
        chip = self._package_chip(report)
        if not chip:
            return False
        candidate = pick_da_for_chip(self.app.settings.da_dir, chip)
        if candidate is None:
            return False
        self._use_da(candidate.path, chip)
        if not quiet:
            self.app.toast(f"DA matched to {chip}: {candidate.name}", "info")
        return True

    def _ensure_da(self) -> bool:
        """Guarantee a usable DA before a flash; ask if the match is ambiguous."""
        current = self.da_field.path()
        if current and Path(current).is_file():
            return True
        chip = self._package_chip()
        candidate = pick_da_for_chip(self.app.settings.da_dir, chip) if chip else None
        if candidate is not None:
            self._use_da(candidate.path, chip)
            return True
        files = scan_da_files(self.app.settings.da_dir)
        if not files:
            self.app.toast(
                "No Download Agent files were found. Check the DA library folder in Settings.",
                "error",
            )
            return False
        chosen = DaPickerDialog.ask(self, chip, files)
        if not chosen:
            self.app.toast("A Download Agent is required before flashing.", "warn")
            return False
        self._use_da(Path(chosen), chip)
        return True

    def _open_firmware_folder(self) -> None:
        text = self.scatter_field.path()
        folder = str(Path(text).parent) if text else ""
        if folder and Path(folder).is_dir():
            open_path(folder)
        else:
            self.app.toast("Select a firmware scatter first.", "warn")

    # -- options / validation -------------------------------------------
    def _options(self) -> MtkOptions:
        snapshot = getattr(self.app, "snapshot", None)
        tool = getattr(snapshot, "antumbra_path", None) if snapshot else None
        if not tool:
            tool, _ = paths.find_tool(
                "antumbra.exe", self.app.settings.get("paths", "antumbra_path") or None
            )
        da_text = self.da_field.path()
        auth_text = self.auth_field.path()
        preloader_text = self.preloader_field.path()
        return MtkOptions(
            tool=Path(tool) if tool else Path("missing-antumbra.exe"),
            da=Path(da_text) if da_text else Path("missing-da.bin"),
            auth=Path(auth_text) if auth_text else None,
            preloader=Path(preloader_text) if preloader_text else None,
            backend=self.backend_combo.currentData() or "libusb",
            log_level="info",
        )

    def _setup_problems(self) -> list[str]:
        problems = validate_options(self._options())
        report = self.report
        if report is not None:
            problems.extend(report.errors)
        if not self.da_field.path():
            if not any("Download Agent" in problem for problem in problems):
                problems.append("Select a Download Agent (DA) file.")
        return problems

    def _validate_clicked(self) -> None:
        self._load_scatter()
        self._refresh_da_prompt()
        problems = self._setup_problems()
        if problems:
            self.app.toast(problems[0], "error")
            return
        if self.report and not self.report.ready:
            self.app.toast(
                f"{len(self.report.missing)} firmware image(s) are missing next to the scatter file.",
                "error",
            )
            return
        self.app.toast("Setup is ready.", "ok")

    # -- scatter ---------------------------------------------------------
    def _autofill_from_folder(self, folder: Path) -> None:
        """Fill empty DA / preloader / auth fields from files in the package."""
        def first(pattern: str) -> Path | None:
            try:
                return next(
                    (item for item in folder.rglob(pattern) if item.is_file()), None
                )
            except OSError:
                return None

        if not self.da_field.path():
            found = first("DA_BR.bin") or first("da_br.bin") or first("DA_*.bin")
            if found is not None:
                self.da_field.set_path(str(found))
        if not self.preloader_field.path():
            found = first("preloader_*.bin") or first("Preloader_*.bin")
            if found is not None:
                self.preloader_field.set_path(str(found))
        if not self.auth_field.path():
            found = first("*.auth")
            if found is not None:
                self.auth_field.set_path(str(found))

    def _load_scatter(self, quiet: bool = False) -> None:
        text = self.scatter_field.path()
        if not text:
            self.report = None
            self.scatter_summary.setText("No scatter file loaded.")
            self.scatter_state.set_state("No package", "muted")
            self._refresh_regions(None)
            self._fill_table()
            return
        path = Path(text)
        if not path.is_file():
            self.report = None
            self.scatter_summary.setText("The selected scatter file does not exist.")
            self.scatter_state.set_state("Not found", "error")
            self._refresh_regions(None)
            self._fill_table()
            return
        report = parse_scatter(path)
        self.report = report
        self._refresh_regions(report)
        known = {partition.name.lower() for partition in report.partitions}
        self._custom_partitions = [
            name for name in self._custom_partitions if name.lower() not in known
        ]
        self._fill_table()
        chip = self._package_chip(report)
        self.scatter_summary.setText(
            f"{report.path.name}  -  {report.summary}"
            + (f"  -  {chip}" if chip else "")
            + (f"  -  {len(report.warnings)} warning(s)" if report.warnings else "")
        )
        if report.errors:
            self.scatter_state.set_state("Invalid", "error")
        elif report.missing:
            self.scatter_state.set_state("Incomplete", "warn")
        elif report.valid:
            self.scatter_state.set_state("Ready", "ok")
        else:
            self.scatter_state.set_state("Unknown", "muted")
        self.package_note.setText(
            report.warnings[0] if report.warnings
            else "All referenced images are present next to the scatter file."
        )
        if not quiet and report.errors:
            self.app.toast(report.errors[0], "error")
        self._autofill_from_folder(path.parent)
        self._auto_fill_da(report, quiet=quiet)
        self._refresh_da_prompt()
        if report.valid and report.path:
            self.app.settings.remember_recent("scatter", report.path)
            self.app.settings.save()

    def _clear_table(self) -> None:
        self.partition_table.blockSignals(True)
        self.partition_table.clear_rows()
        self.partition_table.blockSignals(False)
        self._table_partitions = []
        self._update_select_all()
        self._fill_manager()

    def _record_for(self, name: str):
        if self.report is None:
            return None
        lowered = name.lower()
        for partition in self.report.partitions:
            if partition.name.lower() == lowered:
                return partition
        return None

    def _partition_image(self, name: str) -> Path | None:
        override = self._partition_files.get(name)
        if override is not None:
            return override
        record = self._record_for(name)
        return record.file_path if record is not None else None

    def _refresh_regions(self, report: ScatterReport | None) -> None:
        current = self.region_combo.currentData() or ""
        regions: list[str] = []
        if report is not None:
            regions = sorted({p.region for p in report.partitions if p.region})
        self.region_combo.blockSignals(True)
        self.region_combo.clear()
        self.region_combo.addItem("All regions", "")
        for region in regions:
            self.region_combo.addItem(region, region)
        index = self.region_combo.findData(current)
        self.region_combo.setCurrentIndex(index if index >= 0 else 0)
        self.region_combo.blockSignals(False)

    def _fill_table(self) -> None:
        report = self.report
        if report is None and not self._custom_partitions:
            self._clear_table()
            return
        only_download = self.only_download.isChecked()
        region = self.region_combo.currentData() or ""
        rows: list[tuple[str, ...]] = []
        colors: list[str] = []
        states: list[str] = []
        checks: list[bool] = []
        names: list[str] = []
        if report is not None:
            for partition in report.partitions:
                if only_download and not partition.needs_image:
                    continue
                if region and (partition.region or "") != region:
                    continue
                image = self._partition_image(partition.name)
                if image is not None:
                    file_text = image.name
                    exists = image.is_file()
                    state = "Ready" if exists else "Missing"
                    color = "#FFFFFF" if exists else "#8A8A8A"
                elif partition.needs_image:
                    file_text = "Double-click to load"
                    state = "Missing"
                    color = "#8A8A8A"
                else:
                    file_text = "Double-click to load"
                    state = "Metadata"
                    color = "#6E6E6E"
                rows.append(("", partition.name, partition.size_human, file_text))
                colors.append(color)
                states.append(state)
                checks.append(
                    self._checked.get(partition.name, partition.needs_image)
                )
                names.append(partition.name)
        for custom in ([] if region else self._custom_partitions):
            image = self._partition_image(custom)
            if image is not None:
                exists = image.is_file()
                file_text = image.name
                state = "Ready" if exists else "Missing"
                color = "#FFFFFF" if exists else "#8A8A8A"
            else:
                file_text = "Double-click to load"
                state = "No file"
                color = "#BDBDBD"
            rows.append(("", custom, "custom", file_text))
            colors.append(color)
            states.append(state)
            checks.append(self._checked.get(custom, True))
            names.append(custom)

        self.partition_table.blockSignals(True)
        self.partition_table.set_rows(rows)
        for row_index in range(len(rows)):
            self.partition_table.setRowHeight(row_index, 21)
        from PySide6.QtGui import QColor

        for index, (color, state, is_checked) in enumerate(zip(colors, states, checks)):
            location_item = self.partition_table.item(index, 3)
            if location_item is not None:
                location_item.setForeground(QColor(color))
            name_item = self.partition_table.item(index, 1)
            if name_item is not None:
                name_item.setToolTip(state)
            check_item = QTableWidgetItem("")
            check_item.setFlags(
                Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable
            )
            check_item.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
            self.partition_table.setItem(index, 0, check_item)
            size_item = self.partition_table.item(index, 2)
            if size_item is not None:
                size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self._checked[names[index]] = is_checked
        self.partition_table.blockSignals(False)
        self._table_partitions = names
        self._update_select_all()
        self._fill_manager()

    def _update_select_all(self) -> None:
        if not self._table_partitions:
            self.select_all.blockSignals(True)
            self.select_all.setCheckState(Qt.Unchecked)
            self.select_all.setEnabled(False)
            self.select_all.blockSignals(False)
            return
        states = [self._checked.get(name, False) for name in self._table_partitions]
        self.select_all.setEnabled(True)
        self.select_all.blockSignals(True)
        self.select_all.setCheckState(Qt.Checked if all(states) else Qt.Unchecked)
        self.select_all.blockSignals(False)

    def _toggle_select_all(self, checked: bool) -> None:
        if not self._table_partitions:
            return
        self.partition_table.blockSignals(True)
        for row, name in enumerate(self._table_partitions):
            self._checked[name] = checked
            item = self.partition_table.item(row, 0)
            if item is not None:
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.partition_table.blockSignals(False)
        self._update_select_all()

    def _table_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        row = item.row()
        if 0 <= row < len(self._table_partitions):
            self._checked[self._table_partitions[row]] = (
                item.checkState() == Qt.Checked
            )
            self._update_select_all()

    def _table_double_clicked(self, row: int, _column: int) -> None:
        if not 0 <= row < len(self._table_partitions):
            return
        name = self._table_partitions[row]
        current = self._partition_image(name)
        start = str(current) if current is not None else (
            str(Path(self.scatter_field.path()).parent) if self.scatter_field.path() else ""
        )
        path, _ = QFileDialog.getOpenFileName(
            self, f"Image for {name}", start,
            "Disk images (*.img *.bin);;All files (*.*)",
        )
        if not path:
            return
        self._partition_files[name] = Path(path)
        self._checked[name] = True
        self._fill_table()
        self.app.toast(f"{name}: {Path(path).name} attached.", "info")

    def _add_custom_partition(self) -> None:
        name, accepted = QInputDialog.getText(
            self, "Custom partition",
            "Partition name (letters, digits, underscore, dash or dot):",
        )
        if not accepted:
            return
        name = name.strip().lower()
        if not partition_name_ok(name):
            self.app.toast("Enter a valid partition name.", "error")
            return
        known = (
            {partition.name.lower() for partition in self.report.partitions}
            if self.report is not None else set()
        )
        if name in known or name in self._custom_partitions:
            self.app.toast(f"'{name}' is already in the list.", "warn")
            return
        self._custom_partitions.append(name)
        self._checked[name] = True
        self._fill_table()
        self.app.toast(
            f"Custom partition '{name}' added - double-click it to attach an image.",
            "info",
        )

    def _selected_partitions(self) -> list[str]:
        return [
            name for name in self._table_partitions
            if self._checked.get(name, False)
        ]

    @staticmethod
    def _detail_lines(entries: list[str], limit: int = 8) -> list[str]:
        lines = entries[:limit]
        if len(entries) > limit:
            lines.append(f"... and {len(entries) - limit} more")
        return lines

    def _image_plan(self, names: list[str]) -> tuple[list[tuple[str, Path]], list[str]]:
        """Validate every ticked partition and return (name, image) pairs."""
        plan: list[tuple[str, Path]] = []
        problems: list[str] = []
        for name in names:
            image = self._partition_image(name)
            if image is None:
                problems.append(f"{name}: double-click the row to attach an image.")
                continue
            problem = validate_image(image, f"{name} image")
            if problem:
                problems.append(problem)
                continue
            record = self._record_for(name)
            fit = validate_image_fit(image, record.size_bytes if record else None)
            if fit:
                problems.append(f"{name}: {fit}")
                continue
            plan.append((name, image))
        return plan, problems

    # -- task helpers ----------------------------------------------------
    def _remember_paths(self) -> None:
        settings = self.app.settings
        if self.scatter_field.path():
            settings.remember_recent("scatter", self.scatter_field.path())
        if self.da_field.path():
            settings.remember_recent("da_file", self.da_field.path())
        if self.auth_field.path():
            settings.remember_recent("auth_file", self.auth_field.path())
        folder = self.backup_folder.path()
        if folder:
            settings.remember_recent("backup_folder", folder)
        settings.save()

    def _run_engine(self, name: str, builder, timeout: float | None = 300,
                    on_done=None) -> bool:
        options = self._options()
        problems = self._setup_problems()
        if problems:
            self.app.toast(problems[0], "error")
            return False
        self._remember_paths()
        command = builder(options)

        def job(ctx):
            ctx.progress(-1, name)
            ctx.check_cancel()
            ctx.run_checked(command, action=name, timeout=timeout)
            ctx.ok(f"{name} finished.")

        return self.app.run_task(name, job, quiet=True, on_done=on_done)

    def _confirm(self, title: str, message: str, details=(), phrase: str | None = None,
                 danger: bool = True) -> bool:
        if not self.app.settings.get("behaviour", "confirm_destructive", True):
            return True
        return ConfirmDialog.ask(
            self, title, message, "Continue", phrase=phrase,
            details=details, danger=danger,
        )

    # -- firmware --------------------------------------------------------
    def _flash_firmware(self) -> None:
        self._load_scatter(quiet=True)
        report = self.report
        if report is None or not report.valid:
            self.app.toast("Load a valid scatter file first.", "error")
            return
        mode = self.flash_mode.currentData() or "upgrade"
        plan: list[tuple[str, Path]] = []
        if mode == "download":
            names = self._selected_partitions()
            if not names:
                self.app.toast("Tick at least one partition first.", "warn")
                return
            plan, problems = self._image_plan(names)
            if problems:
                self.app.toast(problems[0], "error")
                return
            if not plan:
                self.app.toast("No ticked partition has an image attached.", "error")
                return
        elif not report.ready:
            names = ", ".join(part.file_name for part in report.missing[:4])
            self.app.toast(
                f"{len(report.missing)} image(s) missing: {names}. Nothing was run.", "error"
            )
            return
        if not self._ensure_da():
            return
        problems = self._setup_problems()
        if problems:
            self.app.toast(problems[0], "error")
            return
        chip = self._package_chip(report)
        da_name = Path(self.da_field.path()).name
        preloader = self.preloader_field.path()
        if mode == "download":
            details = self._detail_lines([
                f"{name}  <-  {image.name} ({format_size(image.stat().st_size)})"
                for name, image in plan
            ])
            details.extend([
                f"Scatter: {report.path}",
                f"Chipset: {chip or 'not detected from the package name'}",
                f"DA: {da_name}",
                "The phone must stay connected until the engine finishes.",
            ])
            confirmed = self._confirm(
                "Download partitions",
                f"Write {len(plan)} selected partition(s) from this package?",
                details=details, phrase="FLASH",
            )
        else:
            confirmed = self._confirm(
                "Flash firmware",
                "Write every downloadable partition from this scatter package?",
                details=[
                    f"Scatter: {report.path}",
                    f"Chipset: {chip or 'not detected from the package name'}",
                    f"DA: {da_name}",
                    f"Preloader: {Path(preloader).name if preloader else 'not set'}",
                    f"Partitions: {len(report.download_partitions)}",
                    "The phone must stay connected until the engine finishes.",
                ],
                phrase="FLASH",
            )
        if not confirmed:
            return
        self._remember_paths()
        auto_reboot = self.auto_reboot.isChecked()
        reboot_mode = self.reboot_combo.currentData() or ""
        task = "Download partitions" if mode == "download" else "Firmware upgrade"

        def job(ctx):
            options = self._options()
            ctx.progress(-1, task)
            ctx.check_cancel()
            if mode == "download":
                total = len(plan)
                for index, (name, image) in enumerate(plan, start=1):
                    label = f"Writing {name} ({index}/{total})"
                    ctx.progress(int((index - 1) * 100 / total), label)
                    ctx.step(f"Write partition {name}")
                    ctx.run_checked(options.write_partition(name, image),
                                    action=f"Write {name}", timeout=None)
                    ctx.progress(int(index * 100 / total), label)
                ctx.ok(f"Wrote {len(plan)} partition(s).")
            else:
                ctx.step("Firmware upgrade")
                ctx.run_checked(options.scatter(report.path),
                                action="Firmware upgrade", timeout=None)
                ctx.progress(100, "Firmware upgrade finished")
                ctx.ok("Firmware upgrade finished.")
            if auto_reboot:
                ctx.step("Auto reboot")
                ctx.run_checked(options.reboot(reboot_mode), action="Auto reboot", timeout=300)
                ctx.ok("Reboot command sent.")

        self.app.run_task(task, job, quiet=True)

    def _read_all(self) -> None:
        folder = self.backup_folder.path()
        if not folder:
            self.app.toast("Select a backup folder first.", "warn")
            return
        if not Path(folder).is_dir():
            self.app.toast("The backup folder does not exist.", "error")
            return
        self._remember_paths()

        def job(ctx):
            options = self._options()
            ctx.step("Read all partitions")
            ctx.note("userdata is skipped.")
            ctx.run_checked(options.read_all(folder), action="Read all partitions", timeout=None)
            ctx.ok(f"Backup written to: {folder}")

        self.app.run_task("Read all partitions", job, quiet=True)

    def _read_selected(self) -> None:
        names = self._selected_partitions()
        if not names:
            self.app.toast("Tick at least one partition first.", "warn")
            return
        folder = self.backup_folder.path()
        if not folder or not Path(folder).is_dir():
            self.app.toast("Select an existing backup folder.", "warn")
            return
        targets = [(name, Path(folder) / f"{name}.bin") for name in names]
        details = self._detail_lines([
            f"{name}  ->  {target.name}" for name, target in targets
        ])
        details.append(f"Folder: {folder}")
        if not self._confirm(
            "Read partitions",
            f"Read {len(targets)} selected partition(s)?",
            details=details, danger=False,
        ):
            return
        self._remember_paths()

        def job(ctx):
            options = self._options()
            for name, target in targets:
                ctx.step(f"Read partition {name}")
                ctx.run_checked(options.read_partition(name, target),
                                action=f"Read {name}", timeout=None)
            ctx.ok(f"Read {len(targets)} partition(s) to {folder}")

        self.app.run_task(f"Read {len(targets)} partition(s)", job, quiet=True)

    def _write_selected(self) -> None:
        names = self._selected_partitions()
        if not names:
            self.app.toast("Tick at least one partition first.", "warn")
            return
        plan, problems = self._image_plan(names)
        if problems:
            self.app.toast(problems[0], "error")
            return
        details = self._detail_lines([
            f"{name}  <-  {image.name} ({format_size(image.stat().st_size)})"
            for name, image in plan
        ])
        details.append("Writing the wrong partition can make the phone unbootable.")
        if not self._confirm(
            "Write partitions",
            f"Write {len(plan)} selected partition(s)?",
            details=details, phrase="WRITE",
        ):
            return
        self._remember_paths()

        def job(ctx):
            options = self._options()
            for name, image in plan:
                ctx.step(f"Write partition {name}")
                ctx.run_checked(options.write_partition(name, image),
                                action=f"Write {name}", timeout=None)
            ctx.ok(f"Wrote {len(plan)} partition(s).")

        self.app.run_task(f"Write {len(plan)} partition(s)", job, quiet=True)

    def _erase_selected(self) -> None:
        names = self._selected_partitions()
        if not names:
            self.app.toast("Tick at least one partition first.", "warn")
            return
        details = self._detail_lines(names)
        details.append("This is a destructive operation and cannot be undone.")
        if not self._confirm(
            "Erase partitions",
            f"Erase {len(names)} selected partition(s)?",
            details=details, phrase="ERASE",
        ):
            return
        self._remember_paths()

        def job(ctx):
            options = self._options()
            for name in names:
                ctx.step(f"Erase partition {name}")
                ctx.run_checked(options.format_partition(name),
                                action=f"Erase {name}", timeout=None)
            ctx.ok(f"Erased {len(names)} partition(s).")

        self.app.run_task(f"Erase {len(names)} partition(s)", job, quiet=True)

    # -- utilities -------------------------------------------------------
    def _set_slot(self) -> None:
        slot = self.slot_combo.currentData() or "a"
        self._run_engine(f"Set active slot {slot.upper()}",
                         lambda options: options.set_active_slot(slot), timeout=300)

    def _auth_file_changed(self, _text: str = "") -> None:
        self._refresh_da_prompt()
        path = self.auth_field.path()
        ready = bool(path) and Path(path).is_file()
        self.auth_steps.set_status(0, "done" if ready else "pending")
        state = getattr(self, "auth_file_state", None)
        if state is not None:
            state.setText(
                f"Auth file: {Path(path).name}" if ready
                else "Auth file: not selected. Pick it in the AUTH FILE slot above."
            )

    def _verify_handshake(self) -> None:
        self.auth_steps.reset()
        if self.auth_field.path() and Path(self.auth_field.path()).is_file():
            self.auth_steps.set_status(0, "done")
        self.auth_steps.set_status(1, "running")
        ok = self._run_engine(
            "DA handshake", lambda o: o.pgpt(), timeout=300,
            on_done=lambda record: self._handshake_finished(bool(record.success)),
        )
        if not ok:
            self.auth_steps.set_status(1, "failed")

    def _handshake_finished(self, success: bool) -> None:
        for index in (1, 2):
            self.auth_steps.set_status(index, "done" if success else "failed")

    def _auth_keys(self) -> None:
        self.auth_steps.reset()
        for index in (0, 1, 2):
            self.auth_steps.set_status(index, "done")
        self.auth_steps.set_status(3, "running")
        ok = self._run_engine(
            "Device keys", lambda o: o.keys(), timeout=300,
            on_done=lambda record: self.auth_steps.set_status(
                3, "done" if record.success else "failed"
            ),
        )
        if not ok:
            self.auth_steps.set_status(3, "failed")

    def _reboot(self) -> None:
        mode = self.reboot_combo.currentData() or ""
        label = self.reboot_combo.currentText()
        self._run_engine(f"Reboot ({label})", lambda options: options.reboot(mode), timeout=300)

    # -- link diagnostics -------------------------------------------------
    def _check_usb_link(self) -> None:
        """Print what ADB, Fastboot and Windows can actually see right now."""
        pnp_script = (
            "$ErrorActionPreference='SilentlyContinue'; "
            "Get-PnpDevice -PresentOnly | "
            "Where-Object { $_.InstanceId -match '^USB' -and "
            "($_.InstanceId -match 'VID_0E8D|VID_18D1|VID_1D4D|VID_2717|VID_22D9' "
            "-or $_.FriendlyName -match 'Android|ADB|Bootloader|Fastboot|MediaTek|Preloader|VCOM|MTK') } | "
            "Select-Object -First 20 Status, Class, FriendlyName, InstanceId | Format-List"
        )

        def job(ctx):
            ctx.progress(-1, "Checking USB link")
            adb_count = 0
            fb_count = 0

            ctx.step("ADB devices")
            adb = self.app.adb("")
            if adb.available:
                result = ctx.run(adb.devices_args(), timeout=30, echo=False)
                devices = parse_adb_devices(result.combined_output)
                for device in devices:
                    adb_count += 1
                    ctx.log(f"ADB  {device.serial}  {device.status_text}", "out")
                if not devices:
                    ctx.log("ADB  no devices listed.", "info")
            else:
                ctx.warn("ADB  adb.exe was not found.")

            ctx.check_cancel()
            ctx.step("Fastboot devices")
            fastboot = self.app.fastboot("")
            if fastboot.available:
                result = ctx.run(fastboot.devices_args(), timeout=30, echo=False)
                devices = parse_fastboot_devices(result.combined_output)
                for device in devices:
                    fb_count += 1
                    ctx.log(f"FASTBOOT  {device.serial}  {device.state}", "out")
                if not devices:
                    ctx.log("FASTBOOT  no devices listed.", "info")
            else:
                ctx.warn("FASTBOOT  fastboot.exe was not found.")

            ctx.check_cancel()
            ctx.step("Windows USB devices")
            result = ctx.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-Command", pnp_script],
                timeout=60, echo=False,
            )
            pnp_text = result.combined_output.strip()
            pnp_count = pnp_text.count("FriendlyName") if pnp_text else 0

            if adb_count or fb_count:
                ctx.ok(
                    f"USB link check finished - {adb_count} ADB, {fb_count} Fastboot device(s)."
                )
            elif pnp_count:
                ctx.warn(
                    f"Windows sees {pnp_count} matching USB interface(s), but ADB and "
                    "Fastboot list none. Install the phone's ADB driver and allow USB "
                    "debugging, then run Restart ADB."
                )
                ctx.note(
                    "A MediaTek preloader/BROM port is expected to appear only in "
                    "Windows Device Manager - it never shows in the model row."
                )
            else:
                ctx.warn("No ADB, Fastboot or MediaTek USB device is present.")
                ctx.note(
                    "Check the cable (data-capable, not charge-only), enable USB "
                    "debugging, set the USB mode to File transfer, then run Restart ADB."
                )
                ctx.note(
                    "A phone in BROM/preloader mode stays out of the model row by "
                    "design; it needs the MediaTek VCOM driver and FLASH attaches it."
                )

        self.app.run_task(
            "USB link check", job, quiet=True,
            on_done=lambda record: self.app.refresh_devices(),
        )

    def _restart_adb(self) -> None:
        """Kill and restart the bundled ADB server, then rescan."""
        def job(ctx):
            ctx.progress(-1, "Restarting ADB")
            adb = self.app.adb("")
            if not adb.available:
                ctx.error("adb.exe was not found - cannot restart the server.")
                return
            ctx.step("Stopping ADB server")
            ctx.run([str(adb.exe), "kill-server"], timeout=30, echo=False)
            ctx.step("Starting ADB server")
            result = ctx.run([str(adb.exe), "start-server"], timeout=60, echo=False)
            if result.ok:
                ctx.ok("ADB server restarted. Rescanning the USB link now.")
            else:
                ctx.error(f"ADB server did not start - {result.summary}.")

        self.app.run_task(
            "Restart ADB", job, quiet=True,
            on_done=lambda record: self.app.refresh_devices(),
        )

    # -- snapshot --------------------------------------------------------
    def on_snapshot(self, snapshot) -> None:
        if snapshot.antumbra_available:
            self.engine_state.set_state("Engine ready", "ok")
        else:
            self.engine_state.set_state("Engine missing", "error")
        self._refresh_da_prompt()
