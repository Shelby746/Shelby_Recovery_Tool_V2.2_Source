"""Main window: shell layout, page switching and task lifecycle."""

from __future__ import annotations

import ctypes
import sys
import traceback
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QByteArray, QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QSize,
    QTimer, Qt, QUrl,
)
from PySide6.QtGui import (
    QDesktopServices, QFont, QIcon, QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGraphicsOpacityEffect,
    QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton,
    QSizePolicy, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from core import paths
from core.adb import Adb
from core.device_manager import DeviceManager, DeviceSnapshot
from core.fastboot import Fastboot
from core.logger import (
    OperationHistory, SessionLog, build_summary, write_text,
)
from core.settings import Settings
from core.tasks import TaskThread
from core.utils import mask_serial, safe_filename
from ui import icons
from ui.console import ConsolePanel
from ui.pages.fastboot_page import FastbootPage
from ui.pages.flash_page import FlashPage
from ui.pages.gsi_page import GsiPage
from ui.pages.root_page import RootPage
from ui.pages.transsion_page import TranssionPage
from ui.shell import DeveloperDialog, HistoryDialog, SideRail, TitleBar
from ui.theme import (
    apply_theme, display_family, enable_dark_title_bar, load_bundled_fonts,
    mono_family, resolve_palette,
)
from ui.widgets import (
    BoxOutline, Card, ConfirmDialog, Toast, animate_fields, make_button,
    set_accent, set_animations_enabled,
)
from ui.motion import animations_enabled


PAGE_ORDER = (
    ("flash", "MTK Flash", "MediaTek scatter firmware, Download Agent and partitions.",
     "chip", FlashPage),
    ("fastboot", "Fastboot", "Bootloader operations: flash, erase, getvar and reboot.",
     "fastboot", FastbootPage),
    ("gsi", "GSI Installer", "Guided 11-step GSI installation and bootloader controls.",
     "gsi", GsiPage),
    ("root", "Root Tools", "Magisk-patched boot images and automated root deployment.",
     "root", RootPage),
    ("transsion", "Transsion", "Scan, remove, restore, disable or enable Transsion packages.",
     "transsion", TranssionPage),
)

PAGE_META = {key: (title, subtitle) for key, title, subtitle, _, _ in PAGE_ORDER}

TAB_ORDER = ("flash", "fastboot", "gsi", "root", "transsion")

TAB_TITLES = {
    "flash": "MTK Flash",
    "fastboot": "Fastboot",
    "gsi": "GSI",
    "root": "Root",
    "transsion": "Transsion",
}

FUNCTION_NAMES = {
    "flash": "FlashFirmware",
    "fastboot": "FastbootTools",
    "gsi": "GsiInstaller",
    "root": "RootTools",
    "transsion": "TranssionTools",
}

MENU_ICONS = {
    "flash": "chip",
    "fastboot": "fastboot",
    "gsi": "gsi",
    "root": "root",
    "transsion": "transsion",
}

# Single-theme build: every tile uses the same white halo.
MENU_HUES = {
    "flash": "#FFFFFF",
    "fastboot": "#FFFFFF",
    "gsi": "#FFFFFF",
    "root": "#FFFFFF",
    "transsion": "#FFFFFF",
}


def function_name(key: str) -> str:
    return FUNCTION_NAMES.get(key, "ShelbyTool")


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None, start_polling: bool = True) -> None:
        super().__init__()
        self.settings = settings or Settings()
        self.history = OperationHistory()
        self.session_log = SessionLog(self.settings.log_dir)
        self.snapshot = DeviceSnapshot()
        self.palette = resolve_palette()
        load_bundled_fonts()
        self.mono = mono_family(self.settings.get("appearance", "font_family", "IBM Plex Mono"))
        self.selected_adb: str | None = None
        self.selected_fastboot: str | None = None
        self.last_result = None
        self._thread: TaskThread | None = None
        self._on_done = None
        self._record_flag = True
        self._current_page = "flash"
        self._busy = False
        self.device_manager: DeviceManager | None = None
        self._progress_value = 0
        self._link_chip: tuple[str, str] = ("READY", "")

        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)

        self._build_ui()
        self._apply_window_icon()
        self.apply_settings()
        self._restore_window()
        self._install_shortcuts()

        last_page = self.settings.get("ui", "last_page", "flash")
        if not self.settings.get("behaviour", "auto_open_last_page", False):
            last_page = "flash"
        self.go(last_page if last_page in self.pages else "flash")
        self._apply_user_name()
        self.title_bar.set_maximized(self.isMaximized())

        if start_polling:
            self.device_manager = DeviceManager(self.settings, self)
            self.device_manager.snapshot.connect(self._on_snapshot)
            self.device_manager.start()
        else:
            self._apply_snapshot(self.snapshot)

        QTimer.singleShot(700, self._maybe_welcome)

    def _maybe_welcome(self) -> None:
        """Greet once per version, so 2.2 introduces itself on first launch."""
        seen = str(self.settings.get("ui", "welcome_version", "") or "")
        if seen == paths.APP_VERSION:
            return
        self.toast(
            f"{paths.APP_NAME} {paths.APP_VERSION} - recovery workspace ready.",
            "info",
        )
        self.settings.set("ui", "welcome_version", paths.APP_VERSION)
        self.settings.save()

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        set_accent(self.palette.accent)
        self.setWindowTitle(f"{paths.APP_NAME} v{paths.APP_VERSION}")
        self.setMinimumSize(1080, 640)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = TitleBar(
            f"SHELBY RECOVERY TOOL  [ Version {paths.APP_VERSION} ]"
        )
        self.title_bar.minimize_requested.connect(self.showMinimized)
        self.title_bar.maximize_requested.connect(self._toggle_maximize)
        self.title_bar.close_requested.connect(self.close)
        self.title_bar.logo_clicked.connect(self._logo_clicked)
        outer.addWidget(self.title_bar)

        self.rail = SideRail(
            tuple((key, TAB_TITLES[key], MENU_ICONS[key]) for key in TAB_ORDER)
        )
        self.menu_buttons = self.rail.items
        self.rail.mode_selected.connect(self.go)
        self.rail.history_item.clicked.connect(self._open_history)
        self.rail.developer_item.clicked.connect(self._open_developer)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.rail)

        max_lines = int(self.settings.get("behaviour", "max_console_lines", 6000) or 6000)
        self.console = ConsolePanel(
            self.mono,
            int(self.settings.get("appearance", "font_size", 10) or 10),
            max_lines,
        )
        self.console.cancel_requested.connect(self.cancel_task)
        self.console.export_requested.connect(self.export_console)
        self.console.setMinimumWidth(320)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.console)
        self.splitter.addWidget(self._build_setting_panel())
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        width = int(self.settings.get("ui", "console_width", 470) or 470)
        width = max(320, min(width, 760))
        self.splitter.setSizes([width, 1400 - width])

        content = QWidget()
        content.setObjectName("WorkspaceHost")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.workspace_header = self._build_workspace_header()
        content_layout.addWidget(self.workspace_header)
        content_layout.addWidget(self.splitter, 1)
        body.addWidget(content, 1)

        outer.addLayout(body, 1)
        outer.addWidget(self._build_bottom_bar())

        self.toast_popup = Toast(root)
        self._relax_wrapped_labels()

        self.stack_effect = QGraphicsOpacityEffect(self.stack)
        self.stack_effect.setOpacity(1.0)
        self.stack.setGraphicsEffect(self.stack_effect)
        self._page_fade = QPropertyAnimation(self.stack_effect, b"opacity", self)
        self._page_fade.setDuration(170)
        self._page_fade.setEasingCurve(QEasingCurve.OutCubic)

        self._progress_anim = QPropertyAnimation(self.status_progress, b"value", self)
        self._progress_anim.setDuration(240)
        self._progress_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._progress_anim.finished.connect(self._progress_animation_done)

        animate_fields(self)

    def _build_workspace_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("WorkspaceHeader")
        bar.setFixedHeight(58)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 0, 16, 0)
        layout.setSpacing(0)

        self.mode_index = QLabel("01")
        self.mode_index.setObjectName("ModeIndex")
        index_font = QFont(display_family())
        index_font.setPointSizeF(10.5)
        index_font.setWeight(QFont.DemiBold)
        index_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)
        self.mode_index.setFont(index_font)
        layout.addWidget(self.mode_index, 0, Qt.AlignVCenter)

        layout.addSpacing(11)

        rule = QFrame()
        rule.setObjectName("HeaderRule")
        rule.setFixedSize(1, 22)
        layout.addWidget(rule, 0, Qt.AlignVCenter)

        layout.addSpacing(14)

        title_box = QWidget()
        title_layout = QVBoxLayout(title_box)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(2)

        self.mode_title = QLabel("MTK FLASH")
        self.mode_title.setObjectName("ModeTitle")
        title_font = QFont(display_family())
        title_font.setPointSizeF(13.0)
        title_font.setWeight(QFont.Bold)
        title_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.6)
        self.mode_title.setFont(title_font)
        title_layout.addWidget(self.mode_title)

        self.mode_sub = QLabel("")
        self.mode_sub.setObjectName("ModeSub")
        title_layout.addWidget(self.mode_sub)

        layout.addWidget(title_box, 0, Qt.AlignVCenter)
        layout.addStretch(1)

        self.auto_check = QCheckBox("Auto")
        self.auto_check.setObjectName("AutoCheck")
        self.auto_check.setChecked(bool(self.settings.get("behaviour", "auto_refresh", True)))
        self.auto_check.setToolTip("Automatically rescan connected devices")
        self.auto_check.toggled.connect(self._set_auto_refresh)
        layout.addWidget(self.auto_check, 0, Qt.AlignVCenter)

        layout.addSpacing(6)

        screenshot = make_button("", "secondary", "camera")
        screenshot.setObjectName("ShellIcon")
        screenshot.setFixedSize(26, 26)
        screenshot.setToolTip("Save a screenshot of the window (Ctrl+Shift+S)")
        screenshot.clicked.connect(self.save_screenshot)
        layout.addWidget(screenshot, 0, Qt.AlignVCenter)

        logs = make_button("", "secondary", "folder")
        logs.setObjectName("ShellIcon")
        logs.setFixedSize(26, 26)
        logs.setToolTip("Open the log folder")
        logs.clicked.connect(self._open_log_folder)
        layout.addWidget(logs, 0, Qt.AlignVCenter)

        layout.addSpacing(12)

        self.mode_chip = QLabel("READY")
        self.mode_chip.setObjectName("ModeChip")
        self.mode_chip.setAlignment(Qt.AlignCenter)
        self.mode_chip.setMinimumWidth(82)
        layout.addWidget(self.mode_chip, 0, Qt.AlignVCenter)

        return bar

    def _set_mode_status(self, text: str, tone: str = "") -> None:
        """Update the workspace chip ("READY", "RUNNING", "USB LINK" ...)."""
        self.mode_chip.setText(text)
        self.mode_chip.setProperty("tone", tone)
        style = self.mode_chip.style()
        style.unpolish(self.mode_chip)
        style.polish(self.mode_chip)

    def _refresh_menu_icons(self) -> None:
        self.rail.set_selected(self._current_page)

    def _menu_selected(self, key: str, animate: bool = True) -> None:
        title, subtitle = PAGE_META.get(key, ("MTK Flash", ""))
        try:
            index = TAB_ORDER.index(key) + 1
        except ValueError:
            index = 1
        self.mode_index.setText(f"{index:02d}")
        self.mode_title.setText(title.upper())
        self.mode_sub.setText(subtitle)
        self.title_bar.set_mode(TAB_TITLES.get(key, title))
        self.rail.set_selected(key)
        if not self._busy:
            self._refresh_link_chip()

    def _refresh_link_chip(self) -> None:
        text, tone = getattr(self, "_link_chip", ("READY", ""))
        self._set_mode_status(text, tone)

    def _build_setting_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("ShelbySetting")
        panel.setMinimumWidth(540)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 8, 12, 0)
        layout.setSpacing(6)

        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        model_label = QLabel("Model")
        model_label.setObjectName("ShelbyModelLabel")
        model_label.setFixedWidth(124)
        model_row.addWidget(model_label, 0, Qt.AlignVCenter)
        self.model_value = QLabel("No device connected")
        self.model_value.setObjectName("ModelValue")
        self.model_value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.model_value.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.model_value.setFixedHeight(26)
        model_row.addWidget(self.model_value, 1)
        model_more = QPushButton("...")
        model_more.setObjectName("ShelbyMore")
        model_more.setFixedSize(26, 24)
        model_more.setToolTip("Open the MTK Flash workspace")
        model_more.clicked.connect(lambda: self.go("flash"))
        BoxOutline.attach(model_more, tone="light", corners=False)
        model_row.addWidget(model_more)
        layout.addLayout(model_row)

        self.stack = QStackedWidget()
        self.stack.setObjectName("WorkspaceStack")
        self.pages: dict[str, QWidget] = {}
        for key, _title, _subtitle, _icon, page_class in PAGE_ORDER:
            page = page_class(self)
            self.pages[key] = page
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        return panel

    def _build_bottom_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("ShelbyBottomBar")
        bar.setFixedHeight(28)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 3, 12, 3)
        layout.setSpacing(12)

        self.status_progress = QProgressBar()
        self.status_progress.setObjectName("ShelbyProgress")
        self.status_progress.setRange(0, 100)
        self.status_progress.setValue(0)
        self.status_progress.setTextVisible(False)
        self.status_progress.setFixedHeight(10)
        self.status_progress.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout.addWidget(self.status_progress, 1)

        self.bar_percent = QLabel("0%")
        self.bar_percent.setObjectName("ShelbyPercent")
        self.bar_percent.setFixedWidth(46)
        self.bar_percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(self.bar_percent)

        self.user_label = QLabel("SHELBY 746")
        self.user_label.setObjectName("ShelbyUser")
        self.user_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.user_label.setToolTip("Developer: Shelby 746")
        layout.addWidget(self.user_label)

        self.credit_label = QLabel("MTK")
        self.credit_label.setObjectName("ShelbyCredit")
        self.credit_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.credit_label.setToolTip("MediaTek flash tool")
        layout.addWidget(self.credit_label)

        self.status_operation = QLabel("Idle")
        self.status_operation.setObjectName("StatusText")
        self.status_operation.setVisible(False)
        layout.addWidget(self.status_operation)
        return bar

    def _relax_wrapped_labels(self) -> None:
        """Let word-wrapped labels shrink instead of forcing horizontal scroll."""
        for page in self.pages.values():
            for label in page.findChildren(QLabel):
                if label.wordWrap():
                    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def _apply_window_icon(self) -> None:
        icon_file = paths.resource_dir() / "assets" / "icons" / "app.ico"
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))
        else:
            self.setWindowIcon(QIcon(icons.logo_pixmap(64, self.palette.accent, self.palette.card)))

    def _install_shortcuts(self) -> None:
        for sequence, callback in (
            ("F5", self.refresh_devices),
            ("Ctrl+L", self.console.clear_console),
            ("Ctrl+E", self.export_console),
            ("Ctrl+F", self.console.focus_search),
            ("Ctrl+Shift+S", self.save_screenshot),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(callback)

    # ------------------------------------------------------------------
    # navigation
    # ------------------------------------------------------------------
    def go(self, key: str) -> None:
        if key not in self.pages:
            key = "flash"
        changed = key != self._current_page
        self.stack.setCurrentWidget(self.pages[key])
        self._current_page = key
        self._menu_selected(key, animate=changed)
        if changed and hasattr(self, "_page_fade"):
            if animations_enabled(self.settings):
                self._page_fade.stop()
                self.stack_effect.setOpacity(0.2)
                self._page_fade.setStartValue(0.2)
                self._page_fade.setEndValue(1.0)
                self._page_fade.start()
            else:
                self.stack_effect.setOpacity(1.0)
        self.console.set_function(function_name(key))
        self.settings.set("ui", "last_page", key)
        page = self.pages[key]
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception:
                self.console.log("error", traceback.format_exc())

    def _logo_clicked(self) -> None:
        self.go("flash")

    # ------------------------------------------------------------------
    # console / status
    # ------------------------------------------------------------------
    def _remember_console_width(self) -> None:
        if self.console.isVisible():
            sizes = self.splitter.sizes()
            if len(sizes) == 2 and sizes[0] > 260:
                self.settings.set("ui", "console_width", sizes[0])

    def toast_message(self, text: str, tone: str = "ok") -> None:
        self.toast_popup.show_message(text, tone)

    # alias used by pages
    def toast(self, text: str, tone: str = "ok") -> None:
        self.toast_message(text, tone)

    def export_console(self, checked: bool = False) -> None:
        self.console.export(self)

    def save_screenshot(self, checked: bool = False) -> Path | None:
        target = self._capture_screenshot("manual")
        if target is None:
            self.toast("The screenshot could not be saved.", "error")
            return None
        self.toast(f"Screenshot saved: {target}", "ok")
        return target

    def _capture_screenshot(self, prefix: str) -> Path | None:
        if not self.isVisible():
            return None
        folder = self.settings.log_dir / "screenshots"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
            pixmap = self.grab()
            if not pixmap.save(str(target), "PNG"):
                return None
            return target
        except OSError:
            return None

    def _open_log_folder(self) -> None:
        folder = self.settings.log_dir
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------
    # settings / theme
    # ------------------------------------------------------------------
    def apply_settings(self) -> None:
        self.palette = resolve_palette()
        load_bundled_fonts()
        self.mono = mono_family(self.settings.get("appearance", "font_family", "IBM Plex Mono"))
        size = int(self.settings.get("appearance", "font_size", 10) or 10)
        set_accent(self.palette.accent)
        set_animations_enabled(animations_enabled(self.settings))
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, self.palette, self.mono, size)
        enable_dark_title_bar(self, not self.palette.light)
        self._refresh_menu_icons()

        self.console.view.setFont(QFont(self.mono, size))
        max_lines = int(self.settings.get("behaviour", "max_console_lines", 6000) or 6000)
        self.console.max_lines = max(500, max_lines)
        self.console.view.document().setMaximumBlockCount(self.console.max_lines)

        log_dir = self.settings.log_dir
        try:
            changed = self.session_log.directory.resolve() != log_dir.resolve()
        except OSError:
            changed = True
        if changed:
            self.session_log.set_directory(log_dir)

        for card in self.findChildren(Card):
            card.refresh_accent()
        if self.device_manager is not None:
            self.device_manager.refresh_now()

    # ------------------------------------------------------------------
    # window state / chrome
    # ------------------------------------------------------------------
    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.title_bar.set_maximized(self.isMaximized())

    def _restore_window(self) -> None:
        raw = self.settings.get("ui", "window_geometry", "") or ""
        restored = False
        if raw:
            try:
                restored = self.restoreGeometry(QByteArray.fromHex(raw.encode("ascii")))
            except (TypeError, ValueError):
                restored = False
        if not restored:
            screen = QApplication.primaryScreen()
            if screen is not None:
                available = screen.availableGeometry()
                self.setMinimumSize(1080, 640)
                self.setWindowState(self.windowState() | Qt.WindowMaximized)
                width = max(1080, min(1440, available.width() - 80))
                height = max(640, min(900, available.height() - 80))
                self.resize(width, height)
            else:
                self.resize(1360, 860)

    def _save_window_state(self) -> None:
        self._remember_console_width()
        self.settings.set(
            "ui", "window_geometry", bytes(self.saveGeometry().toHex()).decode("ascii")
        )
        self.settings.set("ui", "last_page", self._current_page)
        self.settings.save()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.set_maximized(self.isMaximized())

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if hasattr(self, "toast_popup") and self.toast_popup.isVisible():
            self.toast_popup.move(self.width() - self.toast_popup.width() - 28, 128)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._thread is not None and self._thread.isRunning():
            if not ConfirmDialog.ask(
                self, "Operation in progress",
                "Cancel the running operation and exit?",
                "Cancel and exit",
                details=["The current command will be terminated."],
            ):
                event.ignore()
                return
            self._thread.cancel()
            if not self._thread.wait(8000):
                self.toast("The operation is still stopping. Try again in a moment.", "warn")
                event.ignore()
                return
        if self.device_manager is not None:
            self.device_manager.stop()
            self.device_manager.wait(2500)
        self._save_window_state()
        super().closeEvent(event)

    # -- native border resize -------------------------------------------
    def nativeEvent(self, eventType, message):  # noqa: N802 (Qt naming)
        if sys.platform == "win32":
            try:
                is_msg = bytes(eventType) == b"windows_generic_MSG"
            except Exception:
                is_msg = False
            if is_msg:
                try:
                    msg = wintypes.MSG.from_address(int(message))
                except (TypeError, ValueError):
                    return super().nativeEvent(eventType, message)
                if msg.message == 0x0084 and not self.isMaximized() and not self.isFullScreen():
                    lparam = int(msg.lParam) & 0xFFFFFFFF
                    x = ctypes.c_short(lparam & 0xFFFF).value
                    y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                    local = self.mapFromGlobal(QPoint(x, y))
                    w, h = self.width(), self.height()
                    border = 6
                    left = local.x() < border
                    right = local.x() >= w - border
                    top = local.y() < border
                    bottom = local.y() >= h - border
                    if top and left:
                        return True, 13
                    if top and right:
                        return True, 14
                    if bottom and left:
                        return True, 16
                    if bottom and right:
                        return True, 17
                    if left:
                        return True, 10
                    if right:
                        return True, 11
                    if top:
                        return True, 12
                    if bottom:
                        return True, 15
        return super().nativeEvent(eventType, message)

    # ------------------------------------------------------------------
    # device chrome
    # ------------------------------------------------------------------
    def refresh_devices(self, checked: bool = False) -> None:
        if self.device_manager is not None:
            self.device_manager.refresh_now()
        self._apply_snapshot(self.snapshot)

    def _on_snapshot(self, snapshot) -> None:
        self.snapshot = snapshot
        adb_serials = [device.serial for device in snapshot.adb_devices]
        if self.selected_adb not in adb_serials:
            authorized = next(
                (device.serial for device in snapshot.adb_devices if device.authorized), None
            )
            self.selected_adb = authorized or (adb_serials[0] if adb_serials else None)
        fb_serials = [device.serial for device in snapshot.fastboot_devices]
        if self.selected_fastboot not in fb_serials:
            self.selected_fastboot = fb_serials[0] if fb_serials else None

        self._apply_snapshot(snapshot)

        for key, page in self.pages.items():
            if hasattr(page, "on_snapshot"):
                try:
                    page.on_snapshot(snapshot)
                except Exception:
                    self.console.log("error", f"{key} page update failed:\n{traceback.format_exc()}")

    def _apply_snapshot(self, snapshot) -> None:
        adb_device = snapshot.adb_device(self.selected_adb)
        fb_device = snapshot.fastboot_device(self.selected_fastboot)
        serial = self.selected_adb or (adb_device.serial if adb_device else "")
        props = snapshot.props_for(serial) if serial else {}

        if adb_device is not None and adb_device.authorized:
            chip, state = ("USB LINK", "live"), "USB  \u00b7  LINKED"
        elif fb_device is not None:
            chip, state = ("FASTBOOT", "live"), "FASTBOOT  \u00b7  LINKED"
        elif snapshot.adb_devices:
            chip, state = ("USB READY", ""), "USB  \u00b7  DETECTED"
        else:
            chip, state = ("READY", ""), "USB  \u00b7  DISCONNECTED"
        self._link_chip = chip
        if hasattr(self, "title_bar"):
            self.title_bar.set_state(state)
        if not self._busy:
            self._refresh_link_chip()

        if adb_device is not None:
            if not adb_device.authorized:
                label = {
                    "unauthorized": "Unauthorized - allow USB debugging",
                    "offline": "Offline - replug USB",
                }.get(adb_device.state, adb_device.status_text)
                self.model_value.setText(label)
                self.model_value.setToolTip(serial)
            else:
                model = props.get("ro.product.model") or adb_device.model.replace("_", " ")
                device = props.get("ro.product.device") or ""
                label = f"{model} ({device})" if model and device else (model or serial)
                self.model_value.setText(label)
                self.model_value.setToolTip(serial)
        elif fb_device is not None:
            label = f"Fastboot {mask_serial(fb_device.serial)}"
            self.model_value.setText(label)
            self.model_value.setToolTip(fb_device.serial)
        else:
            self.model_value.setText("No device connected")
            self.model_value.setToolTip(
                "ADB and Fastboot only. A MediaTek BROM/preloader device stays "
                "invisible here - the engine connects directly on FLASH. "
                "Press F5 to rescan."
            )

        if adb_device is not None:
            model = props.get("ro.product.model") or adb_device.model.replace("_", " ")
            self.setWindowTitle(
                f"{paths.APP_NAME} v{paths.APP_VERSION}"
                + (f" - {model}" if model else "")
            )
        else:
            self.setWindowTitle(f"{paths.APP_NAME} v{paths.APP_VERSION}")

    def _set_auto_refresh(self, checked: bool) -> None:
        self.settings.set("behaviour", "auto_refresh", bool(checked))
        self.settings.save()
        if self.device_manager is not None:
            self.device_manager.refresh_now()

    # ------------------------------------------------------------------
    # profile
    # ------------------------------------------------------------------
    def _open_history(self) -> None:
        HistoryDialog(self, self.history).exec()

    def _open_developer(self) -> None:
        DeveloperDialog(self).exec()

    def _apply_user_name(self) -> None:
        self.user_label.setText("SHELBY 746")

    # ------------------------------------------------------------------
    # command clients
    # ------------------------------------------------------------------
    def adb(self, serial: str | None = None) -> Adb:
        exe = self.snapshot.adb_path
        if exe is None:
            exe, _ = paths.find_tool(
                "adb.exe", self.settings.get("paths", "platform_tools_dir") or None
            )
        selected = serial if serial is not None else self.selected_adb
        return Adb(exe, selected or None)

    def fastboot(self, serial: str | None = None) -> Fastboot:
        exe = self.snapshot.fastboot_path
        if exe is None:
            exe, _ = paths.find_tool(
                "fastboot.exe", self.settings.get("paths", "platform_tools_dir") or None
            )
        selected = serial if serial is not None else self.selected_fastboot
        return Fastboot(exe, selected or None)

    # ------------------------------------------------------------------
    # tasks
    # ------------------------------------------------------------------
    def run_task(self, name: str, job, on_done=None, record: bool = True,
                 quiet: bool = False) -> bool:
        if self._thread is not None:
            self.toast("An operation is already running. Wait for it to finish or cancel it.", "warn")
            return False
        self.last_result = None
        self._on_done = on_done
        self._record_flag = record
        self._busy = True
        self.console.set_operation(name, True)
        self.console.log("info", f"{name} started.")
        self._set_mode_status("RUNNING", "live")
        self.title_bar.set_state("BUSY")
        self.status_operation.setText(f"Running: {name}")
        self.status_operation.setToolTip(name)
        self.status_progress.setRange(0, 100)
        self.status_progress.setValue(0)
        self.status_progress.setToolTip(name)
        self.bar_percent.setText("0%")
        self._progress_value = 0
        if self.device_manager is not None:
            self.device_manager.set_busy(True)

        thread = TaskThread(name, job, self.session_log, self, quiet=quiet)
        self._thread = thread
        thread.signals.line.connect(self.console.log)
        if not quiet:
            thread.signals.command.connect(self.console.command)
        thread.signals.step.connect(self._task_step)
        thread.signals.progress.connect(self._task_progress)
        thread.signals.completed.connect(self._task_completed)
        thread.start()
        return True

    def _progress_animation_done(self) -> None:
        if self._progress_value >= 0:
            self.bar_percent.setText(f"{self._progress_value}%")

    def cancel_task(self) -> None:
        if self._thread is not None:
            self.console.begin_cancel()
            self._thread.cancel()
            self._set_mode_status("STOPPING", "live")
            self.status_operation.setText("Cancelling the current operation...")
            self.console.log("warn", "Cancellation requested - stopping the current command...")

    def _task_step(self, text: str) -> None:
        self.status_operation.setText(text)
        self.status_operation.setToolTip(text)
        self.status_progress.setToolTip(text)
        self.console.set_phase(text)

    def _task_progress(self, percent: int, label: str) -> None:
        if percent < 0:
            self._progress_anim.stop()
            self._progress_value = -1
            self.status_progress.setRange(0, 0)
            self.bar_percent.setText("\u2026")
        else:
            value = max(0, min(100, percent))
            self._progress_anim.stop()
            self.status_progress.setRange(0, 100)
            if animations_enabled(self.settings) and self._progress_value >= 0:
                self._progress_anim.setStartValue(max(0, min(100, self._progress_value)))
                self._progress_anim.setEndValue(value)
                self._progress_anim.start()
            else:
                self.status_progress.setValue(value)
            self._progress_value = value
            self.bar_percent.setText(f"{value}%")
        if label:
            self.status_operation.setText(label)
            self.status_operation.setToolTip(label)
            self.status_progress.setToolTip(label)
            # The footer follows the live phase; the log pane stays quiet
            # until the engine prints a real line.
            self.console.set_phase(label)

    def _task_completed(self, record) -> None:
        thread = self._thread
        self._thread = None
        done = self._on_done
        record_flag = self._record_flag
        self._on_done = None

        if thread is not None:
            self.last_result = getattr(thread, "result", None)

        record.log_file = str(self.session_log.path)
        if record.error:
            self.console.log("error", record.error)
        if record.success:
            self.console.log(
                "ok", f"{record.name} completed in {record.duration:.1f}s."
            )
        elif record.cancelled:
            self.console.log("warn", f"{record.name} cancelled.")
        else:
            self.console.log("error", f"{record.name} failed.")

        if record_flag:
            screenshot = self._capture_screenshot(safe_filename(record.name, "operation"))
            if screenshot is not None:
                record.screenshots.append(str(screenshot))
            self._write_summary(record)
            self.history.add(record)

        self.console.finish_operation(record)
        if record.success:
            self.status_progress.setRange(0, 100)
            self.status_progress.setValue(100)
            self.bar_percent.setText("100%")
            self._progress_value = 100
            self.status_operation.setText("Last operation: success")
        elif record.cancelled:
            self.status_operation.setText("Last operation: cancelled")
        else:
            self.status_operation.setText("Last operation: failed")
        self.status_operation.setToolTip(record.error or record.name)
        self.status_progress.setToolTip(record.error or record.name)

        self._busy = False
        if self.device_manager is not None:
            self.device_manager.set_busy(False)
        self._refresh_link_chip()
        self.title_bar.set_state(
            "USB  \u00b7  LINKED" if self._link_chip[0] in ("USB LINK", "FASTBOOT")
            else ("USB  \u00b7  DETECTED" if self._link_chip[0] == "USB READY"
                  else "USB  \u00b7  DISCONNECTED")
        )

        if done is not None:
            try:
                done(record)
            except Exception:
                self.console.log("error", f"Post-operation handler failed:\n{traceback.format_exc()}")

        if thread is not None:
            thread.deleteLater()

    def _write_summary(self, record) -> None:
        try:
            text = build_summary(record)
            if record.screenshots:
                text += "Screenshots:\n" + "\n".join(
                    f"  {path}" for path in record.screenshots
                ) + "\n"
            folder = self.settings.log_dir / "summaries"
            target = folder / (
                f"{datetime.now():%Y%m%d_%H%M%S}_{safe_filename(record.name, 'operation')}.txt"
            )
            write_text(target, text)
            self.console.log("info", f"Summary written: {target}")
        except OSError as exc:
            self.console.log("warn", f"Could not write the operation summary: {exc}")
