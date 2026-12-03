"""AMOLED palette and stylesheet generation."""

from __future__ import annotations

import ctypes
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from core import paths


@dataclass(frozen=True)
class Palette:
    key: str
    name: str
    bg: str
    bg2: str
    sidebar: str
    card: str
    card_alt: str
    input_bg: str
    border: str
    text: str
    muted: str
    faint: str
    accent: str
    accent2: str
    success: str
    warning: str
    danger: str
    console_bg: str
    console_text: str
    hover: str
    selected: str
    light: bool = False


AMOLED_KEY = "amoled"
DEFAULT_THEME = AMOLED_KEY

# The single shipped theme: AMOLED black, pure-white type, no hue accents.
AMOLED = Palette(
    key=AMOLED_KEY,
    name="AMOLED Black & White",
    bg="#000000",
    bg2="#060606",
    sidebar="#000000",
    card="#0A0A0A",
    card_alt="#111111",
    input_bg="#0D0D0D",
    border="#242424",
    text="#FFFFFF",
    muted="#A3A3A3",
    faint="#5F5F5F",
    accent="#FFFFFF",
    accent2="#D9D9D9",
    success="#EDEDED",
    warning="#C4C4C4",
    danger="#FFFFFF",
    console_bg="#000000",
    console_text="#F2F2F2",
    hover="#161616",
    selected="#262626",
)

def with_alpha(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.2f})"


def resolve_palette(theme_key: str = "", custom_accent: str = "",
                    custom_themes: list[dict] | None = None) -> Palette:
    """Single shipped theme: AMOLED black and white. Saved keys are ignored."""
    return AMOLED


def mono_family(requested: str) -> str:
    families = set(QFontDatabase.families())
    for candidate in (requested, "IBM Plex Mono", "Cascadia Mono", "Cascadia Code",
                      "Consolas", "Lucida Console", "Courier New"):
        if candidate and candidate in families:
            return candidate
    return "Consolas"


_FONTS_REGISTERED: set[str] = set()


def load_bundled_fonts() -> list[str]:
    """Register the bundled IBM Plex faces, once per process."""
    folder = paths.resource_dir() / "assets" / "fonts"
    if not folder.is_dir():
        return []
    loaded: list[str] = []
    for path in sorted(folder.glob("*.ttf")):
        key = str(path)
        if key in _FONTS_REGISTERED:
            continue
        if QFontDatabase.addApplicationFont(key) >= 0:
            _FONTS_REGISTERED.add(key)
            loaded.append(path.name)
    return loaded


_UI_STACK = ("IBM Plex Sans", "Segoe UI Variable Text", "Segoe UI Variable",
             "Segoe UI", "Tahoma")
_DISPLAY_STACK = ("IBM Plex Sans", "Bahnschrift", "Segoe UI Variable Display",
                  "Segoe UI Semibold", "Segoe UI")


def ui_family() -> str:
    """Installed UI text face: IBM Plex Sans, then Segoe UI Variable."""
    families = set(QFontDatabase.families())
    for name in _UI_STACK:
        if name in families:
            return name
    return "Segoe UI"


def display_family() -> str:
    """Display face for headings: IBM Plex Sans, then Bahnschrift (DIN)."""
    families = set(QFontDatabase.families())
    for name in _DISPLAY_STACK:
        if name in families:
            return name
    return "Segoe UI"


QSS = Template(
    """
* { outline: 0; }
QWidget {
    font-family: "$ui";
    font-size: 13px;
    color: $text;
}
QWidget#Root { background: $bg; }
QMainWindow { background: $bg; }

/* ---------- top chrome ---------- */
QFrame#BrandBar { background: $sidebar; border-bottom: 1px solid $border; }
QFrame#NavBar { background: $bg; border-bottom: 1px solid $border; }
QLabel#BrandTitle { font-size: 14px; font-weight: 700; letter-spacing: 1.4px; color: $text; }
QLabel#BrandSub { font-size: 9px; font-weight: 600; letter-spacing: 1.6px; color: $muted; }
QTabBar#TopTabs { background: transparent; }
QTabBar#TopTabs::tab {
    background: transparent; color: $muted; border: none;
    padding: 0 12px; margin: 0; min-height: 43px;
    font-size: 12px; font-weight: 600;
}
QTabBar#TopTabs::tab:hover { color: $text; background: $hover; }
QTabBar#TopTabs::tab:selected {
    color: $text; background: transparent;
}
QTabBar#TopTabs QToolButton {
    background: $card_alt; border: none; border-radius: 6px; color: $muted;
}

/* ---------- header ---------- */
QFrame#Header { background: $bg; border-bottom: 1px solid $border; }
QLabel#PageTitle { font-family: "$display"; font-size: 18px; font-weight: 700; color: $text; }
QLabel#PageSubtitle { font-size: 11px; color: $muted; }

/* ---------- cards ---------- */
QFrame#Card { background: $card; border: 1px solid $border; border-radius: 14px; }
QFrame#CardAlt { background: $card_alt; border: 1px solid $border; border-radius: 12px; }
QFrame#StatCard { background: $card; border: 1px solid $border; border-radius: 14px; }
QFrame#Hero {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $accent_bg, stop:0.55 $card, stop:1 $card);
    border: 1px solid $accent_soft; border-radius: 16px;
}
QLabel#HeroTitle { font-family: "$display"; font-size: 24px; font-weight: 700; color: $text; }
QLabel#HeroText { color: $muted; font-size: 13px; }
QFrame#Divider { background: $border; border: none; }
QFrame#Banner { background: $warning_bg; border: 1px solid $warning_soft; border-radius: 10px; }
QFrame#Banner[tone="danger"] { background: $danger_bg; border-color: $danger_soft; }
QFrame#Banner[tone="info"] { background: $card_alt; border-color: $border; }
QFrame#Banner[tone="ok"] { background: $success_bg; border-color: $success_soft; }
QLabel#BannerText { color: $text; font-size: 12px; }
QDialog { background: $card; }
QLabel#CardTitle { font-family: "$display"; font-size: 14px; font-weight: 600; color: $text; }
QLabel#CardSubtitle { font-size: 11px; color: $muted; }
QLabel#StatValue { font-family: "$display"; font-size: 19px; font-weight: 700; color: $text; }
QLabel#StatLabel { font-size: 11px; font-weight: 600; color: $muted; letter-spacing: 0.8px; }
QLabel#Muted { color: $muted; }
QLabel#Tiny { color: $faint; font-size: 11px; }
QLabel#ConsoleEmpty { color: $faint; font-size: 12px; }
QLabel#SectionTitle { font-size: 15px; font-weight: 600; color: $text; }
QLabel#FieldLabel { color: $muted; font-size: 11px; font-weight: 600; }

/* ---------- buttons ---------- */
QPushButton {
    background: $card_alt; border: 1px solid $border; border-radius: 9px;
    padding: 8px 12px; color: $text; font-weight: 500;
}
QPushButton:hover { background: $hover; border-color: $accent_soft; }
QPushButton:pressed { background: $selected; }
QPushButton:disabled { color: $faint; background: $card_alt; border-color: $border; }
QPushButton#PrimaryBtn {
    background: $accent; border: 1px solid $accent; color: $on_accent; font-weight: 700;
    padding: 9px 18px;
}
QPushButton#PrimaryBtn:hover { background: $accent2; border-color: $accent2; }
QPushButton#PrimaryBtn:pressed { background: $accent; }
QPushButton#PrimaryBtn:disabled { background: $card_alt; border-color: $border; color: $faint; }
QPushButton#DangerBtn {
    background: transparent; border: 1px solid $danger; color: $danger; font-weight: 600;
}
QPushButton#DangerBtn:hover { background: $danger_soft; }
QPushButton#GhostBtn {
    background: transparent; border: 1px solid transparent; color: $muted; padding: 6px 9px;
}
QPushButton#GhostBtn:hover { color: $text; background: $hover; }
QPushButton#LinkBtn {
    background: transparent; border: none; color: $accent; padding: 2px 4px; font-weight: 600;
}
QPushButton#LinkBtn:hover { color: $accent2; }
QPushButton#SmallBtn { padding: 5px 10px; font-size: 12px; border-radius: 7px; }

/* ---------- inputs ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: $input_bg; border: 1px solid $border; border-radius: 8px;
    padding: 8px 10px; color: $text; selection-background-color: $accent;
    selection-color: $on_accent; min-height: 17px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QLineEdit:disabled, QComboBox:disabled { color: $faint; }
QLineEdit[readOnly="true"] { color: $muted; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow {
    image: url("$chevron_muted"); width: 10px; height: 6px; margin-right: 9px;
}
QComboBox QAbstractItemView {
    background: $card; border: 1px solid $border; border-radius: 8px;
    selection-background-color: $selected; selection-color: $text; padding: 4px;
}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button,
QDoubleSpinBox::down-button { width: 16px; border: none; background: transparent; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("$chevron_up"); width: 8px; height: 5px;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("$chevron_muted"); width: 8px; height: 5px;
}

QPlainTextEdit, QTextEdit {
    background: $input_bg; border: 1px solid $border; border-radius: 8px;
    padding: 8px; color: $text; selection-background-color: $accent;
}
QTextEdit#LogView, QPlainTextEdit#LogView {
    background: $console_bg; border: 1px solid $border; border-radius: 10px;
    color: $console_text; font-family: "$mono"; font-size: ${mono_size}px;
    padding: 10px;
}

/* ---------- tables ---------- */
QTableWidget, QTreeWidget, QListWidget {
    background: $input_bg; border: 1px solid $border; border-radius: 10px;
    gridline-color: $border; alternate-background-color: $card_alt;
    selection-background-color: $selected; selection-color: $text;
}
QTableWidget::item, QTreeWidget::item, QListWidget::item { padding: 5px 6px; }
QHeaderView::section {
    background: $card_alt; color: $muted; border: none; border-right: 1px solid $border;
    border-bottom: 1px solid $border; padding: 7px 8px; font-weight: 600; font-size: 11px;
}
QTableCornerButton::section { background: $card_alt; border: none; }
QTableWidget QTableCornerButton::section { background: $card_alt; }

/* ---------- scroll bars ---------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $scroll_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $scroll; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }

/* ---------- checkbox / radio ---------- */
QCheckBox { color: $text; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid $border; background: $input_bg;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked {
    background: $accent; border-color: $accent; image: url("$check_icon");
}
QRadioButton { color: $text; spacing: 8px; }
QRadioButton::indicator {
    width: 15px; height: 15px; border-radius: 8px;
    border: 1px solid $border; background: $input_bg;
}
QRadioButton::indicator:checked { border: 4px solid $accent; background: $text; }

/* ---------- progress ---------- */
QProgressBar {
    background: $card_alt; border: none; border-radius: 3px; height: 6px;
    text-align: center; color: transparent;
}
QProgressBar::chunk { background: $accent; border-radius: 3px; }

/* ---------- status ---------- */
QFrame#StatusBar { background: $sidebar; border-top: 1px solid $border; }
QLabel#StatusText { color: $muted; font-size: 11px; }
QLabel#Pill {
    border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;
    border: 1px solid $border; color: $muted; background: $card_alt;
}
QLabel#Pill[tone="ok"] { color: $success; border-color: $success_soft; background: $success_bg; }
QLabel#Pill[tone="warn"] { color: $warning; border-color: $warning_soft; background: $warning_bg; }
QLabel#Pill[tone="error"] { color: $danger; border-color: $danger_soft; background: $danger_bg; }
QLabel#Pill[tone="accent"] { color: $accent; border-color: $accent_soft; background: $accent_bg; }

/* ---------- console ---------- */
QFrame#ConsolePanel {
    background: $sidebar; border-left: 1px solid $border; border-top: none;
}
QFrame#ConsoleToolbar { background: transparent; border: none; }
QLabel#ConsoleTitle { font-size: 11px; font-weight: 700; letter-spacing: 1.4px; color: $muted; }

/* ---------- toast ---------- */
QFrame#Toast {
    background: $card; border: 1px solid $accent_soft; border-radius: 10px;
}
QLabel#ToastText { color: $text; font-size: 12px; font-weight: 500; }

/* ---------- misc ---------- */
QSplitter::handle { background: $border; width: 1px; height: 1px; }
QSplitter::handle:hover { background: $accent; }
QToolTip {
    background: $card; color: $text; border: 1px solid $border;
    border-radius: 6px; padding: 5px 8px;
}
QMenu {
    background: $card; border: 1px solid $border; border-radius: 8px; padding: 5px;
}
QMenu::item { padding: 7px 24px 7px 12px; border-radius: 5px; }
QMenu::item:selected { background: $selected; }
QMessageBox { background: $card; }
QMessageBox QLabel { color: $text; }
QTabWidget::pane { border: 1px solid $border; border-radius: 10px; top: -1px; }
QTabBar::tab {
    background: transparent; color: $muted; padding: 8px 16px; border-radius: 8px;
    margin-right: 4px; font-weight: 600;
}
QTabBar::tab:selected { background: $selected; color: $text; }
QTabBar::tab:hover { color: $text; }
"""
)


SHELBY_QSS = Template(
    """
/* =====================================================================
   SHELBY BENCH  ·  single AMOLED theme
   Hairlines, square corners, one white accent. No decorative colour.
   ===================================================================== */

/* ---------- top chrome ---------- */
QFrame#TopBar { background: #000000; border-bottom: 1px solid #141414; }
QPushButton#TitleLogo {
    background: transparent; border: none; border-radius: 3px; padding: 0;
}
QPushButton#TitleLogo:hover { background: #121212; }
QLabel#Wordmark { color: #FFFFFF; }
QLabel#WordmarkSub { color: #6B6B6B; }
QFrame#TopRule { background: #1A1A1A; border: none; }
QLabel#TopMode { color: #8C8C8C; }
QLabel#TopState { color: #5A5A5A; }
QPushButton#WinBtn, QPushButton#WinClose {
    background: transparent; border: none; border-radius: 0; color: #8F8F8F;
    font-size: 12px; padding: 0;
}
QPushButton#WinBtn:hover { background: #161616; color: #FFFFFF; }
QPushButton#WinClose:hover { background: #FFFFFF; color: #000000; }

/* ---------- vertical mode rail ---------- */
QFrame#SideRail { background: #050505; border-right: 1px solid #141414; }
QFrame#RailRule { background: #141414; border: none; }

/* ---------- header utilities ---------- */
QPushButton#ShellIcon {
    background: transparent; border: 1px solid transparent; border-radius: 2px;
    padding: 0;
}
QPushButton#ShellIcon:hover { background: #141414; border-color: #242424; }
QPushButton#ShellIcon:checked { background: #1C1C1C; border-color: #FFFFFF; }

QCheckBox#AutoCheck { color: #9A9A9A; font-size: 10px; spacing: 6px; }
QCheckBox#AutoCheck::indicator {
    width: 12px; height: 12px; border-radius: 1px;
    border: 1px solid #383838; background: #0B0B0B;
}
QCheckBox#AutoCheck::indicator:hover { border-color: #FFFFFF; }
QCheckBox#AutoCheck::indicator:checked {
    background: #FFFFFF; border-color: #FFFFFF; image: url("$check_icon");
}

/* ---------- workspace header ---------- */
QWidget#WorkspaceHost { background: #000000; }
QFrame#WorkspaceHeader { background: #000000; border-bottom: 1px solid #1C1C1C; }
QFrame#HeaderRule { background: #2A2A2A; border: none; }
QLabel#ModeIndex { color: #464646; }
QLabel#ModeTitle { color: #FFFFFF; }
QLabel#ModeSub { color: #747474; font-size: 10px; }
QLabel#ModeChip {
    color: #B8B8B8; border: 1px solid #2A2A2A; border-radius: 2px;
    padding: 3px 8px; font-family: "$ui"; font-size: 9px; font-weight: 700;
}
QLabel#ModeChip[tone="live"] {
    color: #000000; background: #FFFFFF; border-color: #FFFFFF;
}

/* ---------- dialogs ---------- */
QLabel#DeveloperName { font-family: "$display"; color: #FFFFFF; font-size: 17px; font-weight: 800; }
QLabel#DeveloperRole { color: #A8A8A8; font-size: 10px; font-weight: 700; }
QLabel#DeveloperText { color: #8F8F8F; font-size: 11px; }

/* ---------- workspace panel ---------- */
QFrame#ShelbySetting { background: #000000; border-left: none; }
QLabel#ShelbySettingTitle { color: #F2F2F2; font-size: 12px; font-weight: 700; }
QFrame#ShelbySettingRule { background: #1A1A1A; border: none; max-height: 1px; }
QLabel#ShelbyModelLabel { color: #8C8C8C; font-size: 10px; font-weight: 700; }
QLabel#ModelValue {
    color: #FFFFFF; background: transparent; border: none;
    border-bottom: 1px solid #222222; padding: 2px 2px 3px 2px; font-size: 12px;
}
QLabel#ShelbyLoaderLabel { color: #8C8C8C; font-size: 10px; font-weight: 700; }
QLineEdit#ShelbyField, QComboBox#ShelbyField {
    background: #0B0B0B; border: 1px solid #262626; border-radius: 2px;
    color: #EDEDED; padding: 4px 8px; font-size: 11px;
}
QLineEdit#ShelbyField:focus, QComboBox#ShelbyField:focus { border-color: #FFFFFF; }
QLineEdit#ShelbyField[readOnly="true"] { color: #FFFFFF; }
QComboBox#ShelbyField::drop-down { width: 22px; border: none; }
QComboBox#ShelbyField::down-arrow {
    image: url("$chevron_muted"); width: 9px; height: 5px; margin-right: 6px;
}
QComboBox#ShelbyField QAbstractItemView {
    background: #080808; border: 1px solid #262626;
    selection-background-color: #242424; color: #EDEDED;
}
QPushButton#ShelbyMore {
    background: transparent; border: 1px solid #262626; border-radius: 2px;
    color: #9A9A9A; font-weight: 700; padding: 0; font-size: 11px;
}
QPushButton#ShelbyMore:hover { border-color: #5A5A5A; color: #FFFFFF; }

QTabBar#WorkspaceTabs { background: transparent; }
QTabBar#WorkspaceTabs::tab {
    background: transparent; color: #7E7E7E; border: none;
    border-bottom: 2px solid transparent;
    padding: 7px 12px; margin-right: 4px; font-size: 11px; font-weight: 600;
}
QTabBar#WorkspaceTabs::tab:selected {
    color: #FFFFFF; border-bottom: 2px solid #FFFFFF;
}
QTabBar#WorkspaceTabs::tab:hover { color: #E4E4E4; }
QTabBar#WorkspaceTabs QToolButton { background: transparent; border: none; color: #B4B4B4; }
QStackedWidget#WorkspaceStack { background: #000000; }

/* ---------- session console ---------- */
QFrame#ConsolePanel {
    background: #000000; border-right: 1px solid #141414; border-left: none;
}
QFrame#ShelbyFunction { background: #000000; border-bottom: 1px solid #141414; }
QLabel#ShelbyFunctionLabel {
    color: #5A5A5A; font-family: "$mono"; font-size: 9px;
}
QLabel#ShelbyFunctionName {
    color: #FFFFFF; font-family: "$mono"; font-size: 11px; font-weight: 700;
}
QTextEdit#LogView {
    background: #000000; border: none; border-radius: 0; padding: 4px 6px;
    color: #E8E8E8; selection-background-color: #262626;
}
QFrame#ConsoleEmpty { background: transparent; }
QLabel#ConsoleEmptyText {
    color: #3E3E3E; font-family: "$mono"; font-size: 10px;
}
QFrame#ElapsedBar { background: #000000; border-top: 1px solid #141414; }
QLabel#ElapsedText { color: #9A9A9A; font-size: 10px; font-family: "$mono"; }

/* ---------- flash workspace ---------- */
QFrame#FlashConfig { background: #050505; border-bottom: 1px solid #191919; }
QFrame#FlashTabs { background: #050505; border-bottom: 1px solid #191919; }
QWidget#FlashModeRow { background: transparent; }
QComboBox#FlashMode {
    background: #0B0B0B; border: 1px solid #2E2E2E; border-radius: 2px;
    color: #EDEDED; padding: 3px 8px; font-size: 11px;
}
QComboBox#FlashMode::drop-down { width: 22px; border: none; }
QComboBox#FlashMode::down-arrow {
    image: url("$chevron_muted"); width: 9px; height: 5px; margin-right: 6px;
}
QComboBox#FlashMode QAbstractItemView {
    background: #080808; border: 1px solid #262626; color: #EDEDED;
    selection-background-color: #242424;
}
QFrame#FlashStatus { background: #000000; border-bottom: 1px solid #171717; }
QLabel#FlashStatusText { color: #8C8C8C; font-size: 10px; }
QFrame#FlashActions { background: #050505; border-top: 1px solid #191919; }
QFrame#FlashRowTools { background: #050505; border-top: 1px solid #171717; }
QFrame#FlashTablePage { background: #000000; }
QFrame#FlashAdvanced { background: #030303; border-top: 1px solid #1A1A1A; }
QTableWidget#PartitionTable {
    background: #000000; alternate-background-color: #060606; border: none;
}
QTableWidget#PartitionTable::item { padding: 3px 6px; }
QTableWidget#PartitionTable::item:selected { background: #262626; color: #FFFFFF; }
QPushButton#FlashNow {
    background: #FFFFFF; border: 1px solid #FFFFFF; color: #000000;
    font-family: "$display"; font-size: 13px; font-weight: 700; border-radius: 1px;
}
QPushButton#FlashNow:hover { background: #E6E6E6; border-color: #E6E6E6; }
QPushButton#FlashNow:pressed { background: #CFCFCF; border-color: #CFCFCF; }
QPushButton#FlashNow:disabled { background: #1A1A1A; border-color: #1A1A1A; color: #5A5A5A; }

QPushButton#FileSlot {
    background: #080808; border: 1px solid #242424; border-radius: 2px;
    color: #8A8A8A; font-family: "$ui"; font-size: 10px; font-weight: 600;
    text-align: left; padding: 0 10px;
}
QPushButton#FileSlot:hover { background: #121212; border-color: #FFFFFF; color: #FFFFFF; }
QPushButton#FileSlot:pressed { background: #1A1A1A; }
QPushButton#FileSlot[filled="true"] { color: #FFFFFF; border-color: #3A3A3A; }
QPushButton#FileSlot[filled="true"]:hover { border-color: #FFFFFF; }

/* ---------- bottom rail ---------- */
QFrame#ShelbyBottomBar { background: #000000; border-top: 1px solid #141414; }
QProgressBar#ShelbyProgress {
    background: #141414; border: none; border-radius: 0;
}
QProgressBar#ShelbyProgress::chunk { background: #FFFFFF; border-radius: 0; }
QLabel#ShelbyPercent {
    color: #FFFFFF; font-size: 10px; font-weight: 700; font-family: "$mono";
}
QLabel#ShelbyUser { color: #B4B4B4; font-size: 10px; }
QLabel#ShelbyCredit { color: #6E6E6E; font-size: 10px; font-weight: 600; }

/* ---------- global re-tune: square, quiet, hairline ---------- */
QFrame#Card, QFrame#CardAlt, QFrame#StatCard, QFrame#Hero {
    border-radius: 3px; border: 1px solid #1C1C1C; background: #080808;
}
QPushButton {
    background: #0E0E0E; border: 1px solid #242424; border-radius: 2px;
    padding: 6px 12px; color: #EDEDED; font-size: 12px;
}
QPushButton:hover { background: #181818; border-color: #3A3A3A; color: #FFFFFF; }
QPushButton:pressed { background: #222222; }
QPushButton:disabled {
    color: #4E4E4E; border-color: #1A1A1A; background: #0A0A0A;
}
QPushButton#PrimaryBtn {
    background: #FFFFFF; border: 1px solid #FFFFFF; color: #000000; font-weight: 700;
}
QPushButton#PrimaryBtn:hover { background: #E6E6E6; border-color: #E6E6E6; }
QPushButton#PrimaryBtn:disabled {
    background: #1A1A1A; border-color: #1A1A1A; color: #5A5A5A;
}
QPushButton#GhostBtn { background: transparent; border-color: transparent; color: #9A9A9A; }
QPushButton#GhostBtn:hover { background: #141414; color: #FFFFFF; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #0B0B0B; border: 1px solid #262626; border-radius: 2px;
    padding: 5px 8px; color: #EDEDED;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #FFFFFF;
}
QTableWidget, QTreeWidget, QListWidget {
    border-radius: 0; font-size: 11px; border: 1px solid #1A1A1A;
}
QTableWidget::item { padding: 3px 6px; }
QHeaderView::section {
    background: #080808; color: #8A8A8A; border: none;
    border-right: 1px solid #1A1A1A; border-bottom: 1px solid #1A1A1A;
    font-family: "$ui"; font-size: 9px; padding: 6px 8px; font-weight: 700;
}
QSplitter::handle { background: #141414; width: 1px; height: 1px; }
QSplitter::handle:hover { background: #FFFFFF; }
QProgressBar { background: #141414; border: none; border-radius: 0; height: 4px; }
QProgressBar::chunk { background: #FFFFFF; border-radius: 0; }
QCheckBox { padding: 3px 4px; }
QCheckBox#AutoCheck { padding: 2px 3px; }
QCheckBox::indicator {
    width: 13px; height: 13px; border-radius: 2px;
    border: 1px solid #383838; background: #0B0B0B;
}
/* the trace frame owns the hover cue, so the tick box only lifts a shade */
QCheckBox::indicator:hover { border-color: #4A4A4A; background: #141414; }
QCheckBox::indicator:checked {
    background: #FFFFFF; border-color: #FFFFFF; image: url("$check_icon");
}
QCheckBox::indicator:checked:hover { background: #FFFFFF; border-color: #FFFFFF; }

/* ---------- instrument details: hairline, square, no glow ---------- */
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical {
    background: #262626; border-radius: 0; min-height: 32px;
}
QScrollBar::handle:vertical:hover { background: #4A4A4A; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 0; }
QScrollBar::handle:horizontal {
    background: #262626; border-radius: 0; min-width: 32px;
}
QScrollBar::handle:horizontal:hover { background: #4A4A4A; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QLabel#Pill { border-radius: 2px; padding: 2px 8px; }
QFrame#Toast { border-radius: 2px; }
QToolTip { border-radius: 2px; padding: 4px 7px; }
QMenu { border-radius: 2px; }
QMenu::item { border-radius: 0; }
QTabWidget::pane { border-radius: 2px; }
QFrame#Banner { border-radius: 2px; }
QFrame#Card, QFrame#CardAlt, QFrame#StatCard, QFrame#Hero { border-radius: 2px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
"""
)


def _check_icon(color: str) -> str:
    """Write a tick SVG once and return a QSS-safe path."""
    folder = Path(tempfile.gettempdir()) / "shelby-theme"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return ""
    target = folder / f"check_{color.lstrip('#').lower()}.svg"
    if not target.is_file():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
            '<polyline points="3.4 8.3 6.6 11.4 12.7 4.8" fill="none" '
            f'stroke="{color}" stroke-width="2.4" stroke-linecap="round" '
            'stroke-linejoin="round"/></svg>'
        )
        try:
            target.write_text(svg, encoding="utf-8")
        except OSError:
            return ""
    return target.as_posix()


def _chevron_icon(color: str, up: bool = False) -> str:
    """Write a dropdown chevron SVG once and return a QSS-safe path."""
    folder = Path(tempfile.gettempdir()) / "shelby-theme"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return ""
    direction = "up" if up else "down"
    target = folder / f"chevron_{direction}_{color.lstrip('#').lower()}.svg"
    if not target.is_file():
        points = "1.2 5.4 6 1.4 10.8 5.4" if up else "1.2 1.4 6 5.4 10.8 1.4"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 7">'
            f'<polyline points="{points}" fill="none" '
            f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round"/></svg>'
        )
        try:
            target.write_text(svg, encoding="utf-8")
        except OSError:
            return ""
    return target.as_posix()


def build_stylesheet(palette: Palette, mono: str, mono_size: int) -> str:
    load_bundled_fonts()
    on_accent = "#0B0B0B" if QColor(palette.accent).lightnessF() > 0.6 else "#FFFFFF"
    check_icon = _check_icon(on_accent)
    chevron_muted = _chevron_icon(palette.muted)
    chevron_up = _chevron_icon(palette.muted, up=True)
    chevron_accent = _chevron_icon(palette.accent)
    sheet = QSS.substitute(
        bg=palette.bg,
        bg2=palette.bg2,
        sidebar=palette.sidebar,
        card=palette.card,
        card_alt=palette.card_alt,
        input_bg=palette.input_bg,
        border=palette.border,
        text=palette.text,
        muted=palette.muted,
        faint=palette.faint,
        accent=palette.accent,
        accent2=palette.accent2,
        on_accent=on_accent,
        check_icon=check_icon,
        accent_soft=with_alpha(palette.accent, 0.45),
        accent_bg=with_alpha(palette.accent, 0.12),
        success=palette.success,
        success_soft=with_alpha(palette.success, 0.40),
        success_bg=with_alpha(palette.success, 0.12),
        warning=palette.warning,
        warning_soft=with_alpha(palette.warning, 0.40),
        warning_bg=with_alpha(palette.warning, 0.12),
        danger=palette.danger,
        danger_soft=with_alpha(palette.danger, 0.45),
        danger_bg=with_alpha(palette.danger, 0.12),
        console_bg=palette.console_bg,
        console_text=palette.console_text,
        hover=palette.hover,
        selected=palette.selected,
        chevron_muted=chevron_muted,
        chevron_up=chevron_up,
        chevron_accent=chevron_accent,
        scroll=with_alpha(palette.text, 0.18),
        scroll_hover=with_alpha(palette.text, 0.30),
        mono=mono,
        ui=ui_family(),
        display=display_family(),
        mono_size=str(mono_size),
    )
    if palette.key == AMOLED_KEY:
        sheet += SHELBY_QSS.substitute(
            mono=mono,
            ui=ui_family(),
            display=display_family(),
            accent=palette.accent,
            check_icon=check_icon,
            chevron_muted=chevron_muted,
            chevron_up=chevron_up,
            chevron_accent=chevron_accent,
        )
    return sheet


def apply_theme(app: QApplication, palette: Palette, mono: str, mono_size: int) -> None:
    app.setStyle("Fusion")
    load_bundled_fonts()
    ui_family_name = ui_family()
    app.setPalette(_qt_palette(palette))
    font = QFont(ui_family_name, 10)
    font.setHintingPreference(QFont.PreferFullHinting)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(palette, mono, mono_size))


def _qt_palette(palette: Palette) -> QPalette:
    """Dark Qt palette so unstyled widgets (dialogs, viewports) stay black."""
    qt = QPalette()
    text = QColor(palette.text)
    qt.setColor(QPalette.Window, QColor(palette.bg))
    qt.setColor(QPalette.WindowText, text)
    qt.setColor(QPalette.Base, QColor(palette.input_bg))
    qt.setColor(QPalette.AlternateBase, QColor(palette.card_alt))
    qt.setColor(QPalette.ToolTipBase, QColor(palette.card))
    qt.setColor(QPalette.ToolTipText, text)
    qt.setColor(QPalette.Text, text)
    qt.setColor(QPalette.PlaceholderText, QColor(palette.faint))
    qt.setColor(QPalette.Button, QColor(palette.bg2))
    qt.setColor(QPalette.ButtonText, text)
    qt.setColor(QPalette.BrightText, QColor("#FFFFFF"))
    qt.setColor(QPalette.Highlight, QColor(palette.selected))
    qt.setColor(QPalette.HighlightedText, text)
    qt.setColor(QPalette.Link, QColor(palette.accent))
    qt.setColor(QPalette.LinkVisited, QColor(palette.accent2))
    qt.setColor(QPalette.Disabled, QPalette.Text, QColor(palette.faint))
    qt.setColor(QPalette.Disabled, QPalette.WindowText, QColor(palette.faint))
    qt.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(palette.faint))
    return qt


def enable_dark_title_bar(widget: QWidget, dark: bool = True) -> None:
    """Windows 10/11 immersive title bar; silently ignored elsewhere."""
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(int(widget.winId()))
        if not hwnd:
            hwnd = int(widget.winId())
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE, older builds
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass
