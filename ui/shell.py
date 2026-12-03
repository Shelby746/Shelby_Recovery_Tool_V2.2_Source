"""Window chrome: title bar, mode rail and the small shell dialogs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve, QPoint, QRect, QRectF, QSize, Qt, QUrl, QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel,
    QPushButton, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import paths
from core.logger import OperationHistory

from . import icons
from .theme import display_family, ui_family
from .widgets import (
    BoxOutline, DataTable, animations_enabled, make_button, mix_color,
    paint_box_trace,
)


def _tracked_font(point_size: float, weight: QFont.Weight,
                  spacing: float, family: str = "") -> QFont:
    """A UI font with real letter spacing (QSS cannot express it)."""
    font = QFont(family or ui_family())
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    font.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return font


class TitleBar(QFrame):
    """Frameless window header: mark, wordmark, current mode, window buttons."""

    minimize_requested = Signal()
    maximize_requested = Signal()
    close_requested = Signal()
    logo_clicked = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(54)
        self._drag_offset: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0)
        layout.setSpacing(0)

        self.logo_button = QPushButton()
        self.logo_button.setObjectName("TitleLogo")
        self.logo_button.setFixedSize(34, 34)
        self.logo_button.setIcon(icons.logo_icon(34))
        self.logo_button.setIconSize(QSize(34, 34))
        self.logo_button.setCursor(Qt.PointingHandCursor)
        self.logo_button.setFocusPolicy(Qt.NoFocus)
        self.logo_button.setToolTip("MTK Flash")
        self.logo_button.clicked.connect(self.logo_clicked.emit)
        BoxOutline.attach(self.logo_button, tone="light", corners=False)
        layout.addWidget(self.logo_button, 0, Qt.AlignVCenter)

        layout.addSpacing(12)

        wordmark_box = QWidget()
        wordmark_layout = QVBoxLayout(wordmark_box)
        wordmark_layout.setContentsMargins(0, 0, 0, 0)
        wordmark_layout.setSpacing(1)
        wordmark = QLabel("SHELBY")
        wordmark.setObjectName("Wordmark")
        wordmark.setFont(_tracked_font(17.5, QFont.Bold, 2.6, display_family()))
        wordmark_layout.addWidget(wordmark)
        sub = QLabel(f"RECOVERY TOOL  \u00b7  V{paths.APP_VERSION}")
        sub.setObjectName("WordmarkSub")
        sub.setFont(_tracked_font(7.4, QFont.Bold, 2.2, ui_family()))
        wordmark_layout.addWidget(sub)
        layout.addWidget(wordmark_box, 0, Qt.AlignVCenter)

        layout.addSpacing(18)
        rule = QFrame()
        rule.setObjectName("TopRule")
        rule.setFixedSize(1, 24)
        layout.addWidget(rule, 0, Qt.AlignVCenter)
        layout.addSpacing(18)

        self.mode_label = QLabel("MTK FLASH")
        self.mode_label.setObjectName("TopMode")
        self.mode_label.setFont(_tracked_font(9.2, QFont.Bold, 1.8, display_family()))
        layout.addWidget(self.mode_label, 0, Qt.AlignVCenter)

        self.title_label = QLabel(title)
        self.title_label.setVisible(False)
        layout.addWidget(self.title_label)

        layout.addStretch(1)

        self.state_label = QLabel("USB  ·  DISCONNECTED")
        self.state_label.setObjectName("TopState")
        self.state_label.setFont(_tracked_font(8.2, QFont.DemiBold, 1.3, ui_family()))
        layout.addWidget(self.state_label, 0, Qt.AlignVCenter)

        layout.addSpacing(14)

        for glyph, tip, slot in (
            ("\u2014", "Minimize", self.minimize_requested),
            ("\u25a2", "Maximize", self.maximize_requested),
            ("\u2715", "Close", self.close_requested),
        ):
            button = QPushButton(glyph)
            button.setObjectName("WinClose" if tip == "Close" else "WinBtn")
            button.setFixedSize(44, 54)
            button.setCursor(Qt.ArrowCursor)
            button.setToolTip(tip)
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(slot.emit)
            BoxOutline.attach(button, tone="light", corners=False)
            layout.addWidget(button)
            if tip == "Maximize":
                self.max_button = button

        self.setCursor(Qt.ArrowCursor)

    # -- drag / double click ---------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        window = self.window()
        handle = window.windowHandle()
        if handle is not None and handle.startSystemMove():
            event.accept()
            return
        self._drag_offset = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            window = self.window()
            if window.isMaximized():
                return
            window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.maximize_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # -- content ---------------------------------------------------------
    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def set_mode(self, text: str) -> None:
        self.mode_label.setText(text.upper())

    def set_state(self, text: str) -> None:
        self.state_label.setText(text)

    def set_maximized(self, maximized: bool) -> None:
        self.max_button.setText("\u2750" if maximized else "\u25a2")
        self.max_button.setToolTip("Restore" if maximized else "Maximize")


class RailItem(QAbstractButton):
    """One mode in the left rail: icon over a tracked uppercase label.

    Painted by hand because the platform style draws tool-button captions
    flush left and Qt style sheets cannot express letter spacing.
    """

    def __init__(self, icon_name: str, text: str, checkable: bool = True,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RailItem")
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(84, 62)
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._caption = text.upper()
        self._caption_font = _tracked_font(7.0, QFont.Bold, 1.0, ui_family())
        self._icon_off = icons.icon(icon_name, "#7C7C7C", 19).pixmap(19, 19)
        self._icon_hover = icons.icon(icon_name, "#C8C8C8", 19).pixmap(19, 19)
        self._icon_on = icons.icon(icon_name, "#FFFFFF", 19).pixmap(19, 19)
        self._hovered = False
        self._hover = 0.0
        self._select = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover)
        self._select_anim = QVariantAnimation(self)
        self._select_anim.setDuration(190)
        self._select_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._select_anim.valueChanged.connect(self._on_select)
        self.toggled.connect(self._on_toggled)

    def _on_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_select(self, value) -> None:
        self._select = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        if not animations_enabled():
            self._hover = target
            self.update()
            return
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(float(target))
        self._hover_anim.start()

    def _on_toggled(self, checked: bool) -> None:
        self._select_anim.stop()
        target = 1.0 if checked else 0.0
        if not animations_enabled():
            self._select = target
            self.update()
            return
        self._select_anim.setStartValue(self._select)
        self._select_anim.setEndValue(target)
        self._select_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._hovered = True
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._hovered = False
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        select = self._select
        hover = self._hover

        level = round(16 * select + 12 * hover * (1.0 - select))
        if level > 0:
            painter.fillRect(self.rect(), QColor(level, level, level))
        if select > 0.01:
            bar = round(self.height() * select)
            painter.fillRect(
                QRect(0, (self.height() - bar) // 2, 2, bar), QColor("#FFFFFF")
            )

        if self.isChecked() or select > 0.55:
            pixmap = self._icon_on
        elif self._hovered or hover > 0.5:
            pixmap = self._icon_hover
        else:
            pixmap = self._icon_off
        painter.drawPixmap((self.width() - pixmap.width()) // 2, 12, pixmap)

        color = mix_color(
            QColor("#6E6E6E"), QColor("#B4B4B4"), max(hover, 1.0 if self._hovered else 0.0)
        )
        if select > 0.0:
            color = mix_color(color, QColor("#FFFFFF"), select)
        painter.setFont(self._caption_font)
        painter.setPen(color)
        painter.drawText(QRect(0, 36, self.width(), 16), Qt.AlignCenter, self._caption)

        if hover > 0.001:
            paint_box_trace(
                painter, QRectF(self.rect()), hover,
                tone="light", corners=True, fill=False,
            )

    def set_selected(self, selected: bool) -> None:
        self.setChecked(bool(selected))

    def set_accent(self, _color: str) -> None:  # kept for the shell contract
        return


class SideRail(QFrame):
    """Vertical mode strip: five destinations, history and developer at rest."""

    mode_selected = Signal(str)

    def __init__(self, entries: tuple[tuple[str, str, str], ...],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SideRail")
        self.setFixedWidth(86)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 8)
        layout.setSpacing(2)

        self.items: dict[str, RailItem] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for key, label, icon_name in entries:
            item = RailItem(icon_name, label)
            item.clicked.connect(lambda _checked=False, k=key: self.mode_selected.emit(k))
            self._group.addButton(item)
            layout.addWidget(item, 0, Qt.AlignHCenter)
            self.items[key] = item

        layout.addStretch(1)

        rule = QFrame()
        rule.setObjectName("RailRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        layout.addSpacing(6)

        self.history_item = RailItem("clock", "History", checkable=False)
        layout.addWidget(self.history_item, 0, Qt.AlignHCenter)
        self.developer_item = RailItem("user", "Dev", checkable=False)
        layout.addWidget(self.developer_item, 0, Qt.AlignHCenter)

    def set_selected(self, key: str) -> None:
        for name, item in self.items.items():
            item.set_selected(name == key)

    def set_accent(self, _color: str) -> None:
        return



class HistoryDialog(QDialog):
    """Operation history with the log file one double-click away."""

    def __init__(self, parent: QWidget | None, history: OperationHistory) -> None:
        super().__init__(parent)
        self.history = history
        self.setWindowTitle("Operation history")
        self.setMinimumSize(760, 440)
        self.resize(820, 480)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("Operation history")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            "Stored locally. Double-click a row to open its session log."
        )
        subtitle.setObjectName("Tiny")
        layout.addWidget(subtitle)

        self.table = DataTable(
            ("Started", "Operation", "Result", "Elapsed", "Log"), stretch_column=1
        )
        self.table.setMinimumHeight(220)
        layout.addWidget(self.table, 1)

        for record in history.entries:
            result = (
                "Success" if record.success
                else ("Cancelled" if record.cancelled else "Failed")
            )
            self.table.insertRow(self.table.rowCount())
            row = self.table.rowCount() - 1
            for column, value in enumerate((
                record.started,
                record.name,
                result,
                f"{record.duration:.1f}s",
                Path(record.log_file).name if record.log_file else "",
            )):
                self.table.setItem(row, column, QTableWidgetItem(value))
            tone = "#FFFFFF" if record.success else ("#BDBDBD" if record.cancelled else "#8A8A8A")
            self.table.item(row, 2).setForeground(QColor(tone))

        self.table.cellDoubleClicked.connect(self._open_log)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close = make_button("Close", "secondary", "close")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)

    def _open_log(self, row: int, _column: int) -> None:
        if not 0 <= row < len(self.history.entries):
            return
        path = self.history.entries[row].log_file
        if path and Path(path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class DeveloperDialog(QDialog):
    """About the developer, shown from the top menu."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Developer")
        self.setFixedSize(420, 236)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(8)

        badge = QLabel()
        badge.setPixmap(icons.mark_pixmap(54, mono=True))
        badge.setFixedSize(54, 54)
        layout.addWidget(badge, 0, Qt.AlignHCenter)

        name = QLabel("SHELBY 746")
        name.setObjectName("DeveloperName")
        name.setAlignment(Qt.AlignCenter)
        layout.addWidget(name)

        role = QLabel("MediaTek Recovery Tool  -  Developer")
        role.setObjectName("DeveloperRole")
        role.setAlignment(Qt.AlignCenter)
        layout.addWidget(role)

        line = QFrame()
        line.setObjectName("ShelbySettingRule")
        line.setFixedHeight(1)
        layout.addWidget(line)

        version = QLabel(
            f"{paths.APP_NAME}  v{paths.APP_VERSION}\n"
            "Scatter firmware, Download Agent, auth and partition tools."
        )
        version.setObjectName("DeveloperText")
        version.setAlignment(Qt.AlignCenter)
        version.setWordWrap(True)
        layout.addWidget(version)

        layout.addStretch(1)
        close = make_button("Close", "secondary", "close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)
