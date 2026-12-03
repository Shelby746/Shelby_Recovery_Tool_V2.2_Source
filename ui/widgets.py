"""Shared widgets used by the pages."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from PySide6.QtCore import (
    QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect,
    QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QTabBar, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import icons
from .theme import Palette, with_alpha

_ACCENT = "#FFFFFF"
_ANIMATIONS = True


def set_accent(color: str) -> None:
    global _ACCENT
    _ACCENT = color or _ACCENT


def set_animations_enabled(enabled: bool) -> None:
    global _ANIMATIONS
    _ANIMATIONS = bool(enabled)


def animations_enabled() -> bool:
    return _ANIMATIONS


def accent_color() -> str:
    return _ACCENT


def contrast_on(color: str) -> str:
    return "#0B0B0B" if QColor(color).lightnessF() > 0.6 else "#FFFFFF"


def mix_color(start: QColor, end: QColor, amount: float) -> QColor:
    """Linear blend between two colours, clamped to 0..1."""
    amount = max(0.0, min(1.0, float(amount)))
    return QColor(
        round(start.red() + (end.red() - start.red()) * amount),
        round(start.green() + (end.green() - start.green()) * amount),
        round(start.blue() + (end.blue() - start.blue()) * amount),
    )


def _trace_point(rect: QRectF, progress: float) -> QPointF:
    """Position of the scan head along the perimeter, clockwise from top-left."""
    span = max(0.0, min(1.0, progress)) * 4.0
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    if span <= 1.0:
        return QPointF(left + (right - left) * span, top)
    if span <= 2.0:
        return QPointF(right, top + (bottom - top) * (span - 1.0))
    if span <= 3.0:
        return QPointF(right - (right - left) * (span - 2.0), bottom)
    return QPointF(left, bottom - (bottom - top) * (span - 3.0))


def paint_box_trace(painter: QPainter, rect: QRectF, progress: float,
                    tone: str = "light", corners: bool = True,
                    pressed: bool = False, fill: bool = True) -> None:
    """Draw the animated 1 px box frame used across the interface.

    The frame is traced clockwise, leaving a small scan head on the edge.
    ``tone`` picks white for dark surfaces and near-black for the filled
    primary button.  Callers that paint their own background pass
    ``fill=False``.
    """
    progress = max(0.0, min(1.0, float(progress)))
    if progress <= 0.001 or rect.width() < 2 or rect.height() < 2:
        return

    base = QColor("#FFFFFF" if tone == "light" else "#0B0B0B")
    if fill:
        tint = QColor(base)
        if pressed:
            tint.setAlpha(18 if tone == "light" else 14)
        else:
            tint.setAlpha(round((7 if tone == "light" else 10) * progress))
        painter.fillRect(rect, tint)

    frame = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    if frame.width() <= 1 or frame.height() <= 1:
        return

    pen = QPen(base, 1.0)
    pen.setCapStyle(Qt.FlatCap)
    pen.setJoinStyle(Qt.MiterJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    if progress >= 0.999:
        painter.drawRect(frame)
    else:
        spans = []
        for index in range(4):
            spans.append(max(0.0, min(1.0, (progress - index * 0.25) / 0.25)))
        if spans[0] > 0:
            painter.drawLine(
                QPointF(frame.left(), frame.top()),
                QPointF(frame.left() + frame.width() * spans[0], frame.top()),
            )
        if spans[1] > 0:
            painter.drawLine(
                QPointF(frame.right(), frame.top()),
                QPointF(frame.right(), frame.top() + frame.height() * spans[1]),
            )
        if spans[2] > 0:
            painter.drawLine(
                QPointF(frame.right(), frame.bottom()),
                QPointF(frame.right() - frame.width() * spans[2], frame.bottom()),
            )
        if spans[3] > 0:
            painter.drawLine(
                QPointF(frame.left(), frame.bottom()),
                QPointF(frame.left(), frame.bottom() - frame.height() * spans[3]),
            )
        head = _trace_point(frame, progress)
        head_color = QColor(base)
        head_color.setAlpha(235)
        painter.setPen(Qt.NoPen)
        painter.setBrush(head_color)
        painter.drawEllipse(head, 1.7, 1.7)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(pen)

    if corners and min(frame.width(), frame.height()) >= 34 and progress > 0.3:
        shade = QColor(base)
        shade.setAlpha(round(150 * min(1.0, (progress - 0.3) / 0.7)))
        painter.setPen(QPen(shade, 1.0))
        inset = 3.0
        length = min(7.0, min(frame.width(), frame.height()) * 0.16)
        left, top = frame.left() + inset, frame.top() + inset
        right, bottom = frame.right() - inset, frame.bottom() - inset
        painter.drawLine(QPointF(left, top), QPointF(left + length, top))
        painter.drawLine(QPointF(left, top), QPointF(left, top + length))
        painter.drawLine(QPointF(right, top), QPointF(right - length, top))
        painter.drawLine(QPointF(right, top), QPointF(right, top + length))
        painter.drawLine(QPointF(left, bottom), QPointF(left + length, bottom))
        painter.drawLine(QPointF(left, bottom), QPointF(left, bottom - length))
        painter.drawLine(QPointF(right, bottom), QPointF(right - length, bottom))
        painter.drawLine(QPointF(right, bottom), QPointF(right, bottom - length))

    if pressed:
        shade = QColor(base)
        shade.setAlpha(80 if tone == "light" else 55)
        inner = frame.adjusted(3.0, 3.0, -3.0, -3.0)
        if inner.width() > 2 and inner.height() > 2:
            painter.setPen(QPen(shade, 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(inner)


class _BoxOverlay(QWidget):
    """Transparent child that paints the trace frame above its target."""

    def __init__(self, target: QWidget, tone: str, corners: bool,
                 fill: bool = True) -> None:
        super().__init__(target)
        self._progress = 0.0
        self._pressed = False
        self._tone = tone
        self._corners = corners
        self._fill = fill
        self.setObjectName("BoxTrace")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()

    def progress(self) -> float:
        return self._progress

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.setVisible(self._progress > 0.002)
        self.update()

    def set_pressed(self, pressed: bool) -> None:
        self._pressed = bool(pressed)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        paint_box_trace(
            painter, QRectF(self.rect()), self._progress,
            tone=self._tone, corners=self._corners, pressed=self._pressed,
            fill=self._fill,
        )


class BoxOutline(QObject):
    """Hover/press trace frame for any rectangular widget.

    The overlay is a transparent child, so the target's layout never moves.
    Call attach once per widget.
    """

    def __init__(self, target: QWidget, tone: str = "light",
                 corners: bool = True, fill: bool = True) -> None:
        super().__init__(target)
        self.target = target
        self.overlay = _BoxOverlay(target, tone, corners, fill)
        self.overlay.setGeometry(target.rect())
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(210)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(
            lambda value: self.overlay.set_progress(float(value))
        )
        target.installEventFilter(self)
        self.overlay.raise_()

    @classmethod
    def attach(cls, target: QWidget, tone: str = "light",
               corners: bool = True, fill: bool = True) -> "BoxOutline":
        existing = getattr(target, "_box_outline", None)
        if existing is not None:
            return existing
        outline = cls(target, tone, corners, fill)
        target._box_outline = outline
        return outline

    def refresh(self) -> None:
        self.overlay.setGeometry(self.target.rect())
        self.overlay.raise_()
        self.overlay.update()

    def _animate(self, target: float) -> None:
        self._anim.stop()
        if not animations_enabled():
            self.overlay.set_progress(target)
            return
        self._anim.setStartValue(self.overlay.progress())
        self._anim.setEndValue(float(target))
        self._anim.start()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is not self.target:
            return False
        kind = event.type()
        if kind == QEvent.Enter:
            self._animate(1.0)
        elif kind == QEvent.Leave:
            self.overlay.set_pressed(False)
            self._animate(0.0)
        elif kind == QEvent.Resize:
            self.overlay.setGeometry(self.target.rect())
            self.overlay.raise_()
        elif kind in (QEvent.Show, QEvent.ChildAdded):
            self.overlay.raise_()
        elif kind == QEvent.Hide:
            self.overlay.set_pressed(False)
            self.overlay.hide()
        elif kind == QEvent.MouseButtonPress:
            self.overlay.set_pressed(True)
        elif kind == QEvent.MouseButtonRelease:
            self.overlay.set_pressed(False)
        elif kind == QEvent.EnabledChange and not self.target.isEnabled():
            self._animate(0.0)
        return False


class TabBoxAnimation(QObject):
    """Crossing frame that follows the hovered workspace tab."""

    def __init__(self, tabs: QTabBar) -> None:
        super().__init__(tabs)
        self.tabs = tabs
        self.overlay = _BoxOverlay(tabs, "light", False)
        self._index = -1
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(
            lambda value: self.overlay.set_progress(float(value))
        )
        tabs.setMouseTracking(True)
        tabs.installEventFilter(self)

    def _animate(self, target: float) -> None:
        self._anim.stop()
        if not animations_enabled():
            self.overlay.set_progress(target)
            return
        self._anim.setStartValue(self.overlay.progress())
        self._anim.setEndValue(float(target))
        self._anim.start()

    def _place(self) -> None:
        if 0 <= self._index < self.tabs.count():
            rect = self.tabs.tabRect(self._index)
            if not rect.isNull():
                self.overlay.setGeometry(rect)
                self.overlay.raise_()

    def _set_index(self, index: int) -> None:
        if index == self._index:
            return
        self._index = index
        if index < 0:
            self._animate(0.0)
            return
        self._place()
        self.overlay.set_progress(0.0)
        self._animate(1.0)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is not self.tabs:
            return False
        kind = event.type()
        if kind == QEvent.MouseMove:
            self._set_index(self.tabs.tabAt(event.position().toPoint()))
        elif kind == QEvent.Leave:
            self._set_index(-1)
        elif kind in (QEvent.Resize, QEvent.Show):
            self._place()
        elif kind == QEvent.Hide:
            self.overlay.hide()
        return False


def animate_tabs(tabs: QTabBar) -> TabBoxAnimation:
    existing = getattr(tabs, "_box_tabs", None)
    if existing is None:
        existing = TabBoxAnimation(tabs)
        tabs._box_tabs = existing
    return existing


def animate_fields(root: QWidget) -> None:
    """Give every box-like input the same hover frame.

    Combo boxes and text fields trace their own border; check boxes trace the
    whole control so the tick box and its caption read as one target.
    """
    for widget in root.findChildren(QWidget):
        if isinstance(widget, QCheckBox):
            BoxOutline.attach(widget, tone="light", corners=False)
            continue
        if not isinstance(widget, (QComboBox, QLineEdit)):
            continue
        parent = widget.parentWidget()
        if isinstance(parent, QComboBox) and parent.lineEdit() is widget:
            continue
        BoxOutline.attach(widget, tone="light", corners=False)


# ---------------------------------------------------------------------------
# buttons
# ---------------------------------------------------------------------------
def make_button(text: str, kind: str = "secondary", icon_name: str | None = None,
                tooltip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    names = {"primary": "PrimaryBtn", "secondary": "", "danger": "DangerBtn",
             "ghost": "GhostBtn", "link": "LinkBtn", "small": "SmallBtn"}
    name = names.get(kind, "")
    if name:
        button.setObjectName(name)
    if kind == "small":
        button.setProperty("class", "small")
    button.setMinimumHeight(34 if kind != "ghost" else 28)
    if icon_name:
        color = contrast_on(_ACCENT) if kind == "primary" else "#A8A8A8"
        button.setIcon(icons.icon(icon_name, color, 18))
        button.setIconSize(QSize(16, 16))
    if tooltip:
        button.setToolTip(tooltip)
    if kind != "link":
        BoxOutline.attach(button, tone="dark" if kind == "primary" else "light")
    return button


# ---------------------------------------------------------------------------
# layout helpers
# ---------------------------------------------------------------------------
class Card(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", icon_name: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._box_outline = BoxOutline.attach(
            self, tone="light", corners=True, fill=False
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)
        self.header: QHBoxLayout | None = None
        self.title_label: QLabel | None = None

        if title:
            header = QHBoxLayout()
            header.setSpacing(10)
            if icon_name:
                badge = QLabel()
                badge.setPixmap(icons.icon(icon_name, accent_color(), 18).pixmap(18, 18))
                badge.setFixedSize(24, 24)
                badge.setAlignment(Qt.AlignCenter)
                header.addWidget(badge, 0, Qt.AlignTop)
            titles = QVBoxLayout()
            titles.setSpacing(1)
            title_label = QLabel(title)
            title_label.setObjectName("CardTitle")
            self.title_label = title_label
            titles.addWidget(title_label)
            # Page copy stays quiet: card subtitles are intentionally not shown.
            header.addLayout(titles, 1)
            outer.addLayout(header)
            self.header = header

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        self._align_checked = False

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        if self._align_checked:
            return
        self._align_checked = True
        # Cards in a shared grid row are stretched to the tallest sibling. Keep
        # their content pinned to the top instead of letting the layout spread
        # the leftover height between every label and field.
        if not self._has_expanding_child():
            self.body.addStretch(1)

    def _has_expanding_child(self) -> bool:
        for widget in self.findChildren(QWidget):
            policy = widget.sizePolicy().verticalPolicy()
            if policy.value & QSizePolicy.ExpandFlag.value:
                return True
        return False

    def refresh_accent(self) -> None:
        self._box_outline.refresh()

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout) -> None:
        self.body.addLayout(layout)

    def add_header_widget(self, widget: QWidget) -> None:
        if self.header is not None:
            self.header.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)

    def add_row(self, *widgets: QWidget, stretch_last: bool = False) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        for index, widget in enumerate(widgets):
            row.addWidget(widget, 1 if (stretch_last and index == len(widgets) - 1) else 0)
        self.body.addLayout(row)
        return row


class ReflowGrid(QWidget):
    """Two-column card grid that stacks into one column when space is tight."""

    def __init__(self, spacing: int = 16, min_two_column_width: int = 0,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._specs: list[tuple[QWidget, int, int, int, int]] = []
        self._compact: bool | None = None
        self._min_two_column_width = min_two_column_width

    def setSpacing(self, spacing: int) -> None:  # noqa: N802 (Qt naming)
        self._grid.setSpacing(spacing)

    def setColumnStretch(self, column: int, stretch: int) -> None:  # noqa: N802
        self._grid.setColumnStretch(column, stretch)

    def addWidget(self, widget: QWidget, row: int, column: int,  # noqa: N802
                  rowspan: int = 1, colspan: int = 1) -> None:
        self._specs.append((widget, row, column, rowspan, colspan))
        self._grid.addWidget(widget, row, column, rowspan, colspan)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        while self._grid.count():
            self._grid.takeAt(0)
        if compact:
            ordered = sorted(self._specs, key=lambda spec: (spec[1], spec[2]))
            for index, (widget, *_rest) in enumerate(ordered):
                self._grid.addWidget(widget, index, 0)
            self._grid.setColumnStretch(0, 1)
            self._grid.setColumnStretch(1, 0)
        else:
            for widget, row, column, rowspan, colspan in self._specs:
                self._grid.addWidget(widget, row, column, rowspan, colspan)
            self._grid.setColumnStretch(0, 1)
            self._grid.setColumnStretch(1, 1)

    def needs_compact(self, width: int) -> bool:
        columns: dict[int, int] = {}
        for widget, _row, column, _rowspan, _colspan in self._specs:
            columns[column] = max(columns.get(column, 0),
                                  widget.minimumSizeHint().width())
        needed = sum(columns.values()) + self._grid.spacing() * max(0, len(columns) - 1)
        return width < max(needed + 8, self._min_two_column_width)


class Page(QWidget):
    """Scrollable page body with consistent margins."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        self.body = QVBoxLayout(holder)
        self.body.setContentsMargins(14, 12, 14, 14)
        self.body.setSpacing(12)
        self.scroll.setWidget(holder)
        outer.addWidget(self.scroll)
        self._reflows: list[ReflowGrid] = []

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        if isinstance(widget, ReflowGrid):
            self._reflows.append(widget)
        return widget

    def add_layout(self, layout) -> None:
        self.body.addLayout(layout)

    def add_stretch(self) -> None:
        self.body.addStretch(1)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._update_reflows()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._update_reflows()

    def _update_reflows(self) -> None:
        if not self._reflows:
            return
        margins = self.body.contentsMargins()
        available = self.width() - margins.left() - margins.right()
        for grid in self._reflows:
            grid.set_compact(grid.needs_compact(available))


class SectionHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 6, 0, 0)
        layout.setSpacing(2)
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        # Subtitles are suppressed across pages to remove descriptive clutter.


def field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    return line


# ---------------------------------------------------------------------------
# status pills
# ---------------------------------------------------------------------------
class Pill(QLabel):
    def __init__(self, text: str = "", tone: str = "muted", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.set_state(text, tone)

    def set_state(self, text: str, tone: str = "muted") -> None:
        self.setText(text)
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)
        self.adjustSize()


class InfoBanner(QFrame):
    def __init__(self, text: str = "", tone: str = "warn", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Banner")
        self.setProperty("tone", tone)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(18, 18)
        layout.addWidget(self.icon, 0, Qt.AlignTop)
        self.label = QLabel(text)
        self.label.setObjectName("BannerText")
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.set_text(text, tone)

    def set_text(self, text: str, tone: str = "warn") -> None:
        self.label.setText(text)
        self.setProperty("tone", tone)
        colors = {"warn": "#BDBDBD", "danger": "#FFFFFF", "info": "#A8A8A8",
                  "ok": "#FFFFFF"}
        self.icon.setPixmap(
            icons.icon("warning" if tone in {"warn", "danger"} else "info",
                       colors.get(tone, "#BDBDBD"), 18).pixmap(18, 18)
        )
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(bool(text))


# ---------------------------------------------------------------------------
# file pickers
# ---------------------------------------------------------------------------
class DropLineEdit(QLineEdit):
    """QLineEdit that accepts a path dragged from Explorer."""

    dropped = Signal(str)

    def __init__(self, mode: str = "file", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = mode
        self.setAcceptDrops(True)

    def _dropped_path(self, event) -> Path | None:
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if self._mode == "dir":
                if path.is_dir():
                    return path
                if path.is_file():
                    return path.parent
            elif path.is_file():
                return path
        return None

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._dropped_path(event) is not None:
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._dropped_path(event) is not None:
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        path = self._dropped_path(event)
        if path is None:
            super().dropEvent(event)
            return
        self.setText(str(path))
        event.acceptProposedAction()


class FileField(QWidget):
    changed = Signal(str)

    def __init__(self, label: str = "", mode: str = "file",
                 file_filter: str = "All files (*.*)", placeholder: str = "",
                 parent: QWidget | None = None,
                 inline_label: bool = False, compact: bool = False) -> None:
        super().__init__(parent)
        self.mode = mode
        self.file_filter = file_filter
        self.title = label or "Select a file"
        self._caption = (label or "File").upper()
        self.slot: QPushButton | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        controls = QWidget(self)
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.edit = DropLineEdit(mode)
        self.edit.setPlaceholderText(placeholder or "No file selected")
        self.edit.setClearButtonEnabled(True)
        self.edit.setToolTip("Drag a path here from Explorer, or use Browse")
        self.button = make_button("Browse", "secondary", "folder")
        self.button.setFixedWidth(96)
        row.addWidget(self.edit, 1)
        row.addWidget(self.button, 0)

        if compact:
            # One-line slot: caption and file name in a single bordered box.
            # The edit and Browse button stay alive but out of the layout.
            controls.hide()
            self.slot = QPushButton(self)
            self.slot.setObjectName("FileSlot")
            self.slot.setFixedHeight(34)
            self.slot.setCursor(Qt.PointingHandCursor)
            self.slot.setFocusPolicy(Qt.NoFocus)
            self.slot.clicked.connect(self._browse)
            self.slot.setAcceptDrops(True)
            self.slot.installEventFilter(self)
            BoxOutline.attach(self.slot, tone="light", corners=True, fill=False)
            layout.addWidget(self.slot)
        elif label and inline_label:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            caption = field_label(label)
            caption.setFixedWidth(124)
            line.addWidget(caption, 0, Qt.AlignVCenter)
            line.addWidget(controls, 1)
            layout.addLayout(line)
        elif label:
            layout.addWidget(field_label(label))
            layout.addWidget(controls)
        else:
            layout.addWidget(controls)
        self.button.clicked.connect(self._browse)
        self.edit.textChanged.connect(self._text_changed)
        self._sync_slot()

    def _browse(self) -> None:
        start = self.edit.text().strip()
        if self.mode == "dir":
            path = QFileDialog.getExistingDirectory(self, self.title, start)
        elif self.mode == "save":
            path, _ = QFileDialog.getSaveFileName(self, self.title, start, self.file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self.title, start, self.file_filter)
        if path:
            self.edit.setText(path)

    def path(self) -> str:
        return self.edit.text().strip()

    def set_path(self, value: str | None) -> None:
        self.edit.setText(value or "")
        self.edit.setCursorPosition(0)
        self._sync_slot()

    def _text_changed(self, _text: str = "") -> None:
        self._sync_slot()
        self.changed.emit(self.path())

    def _sync_slot(self) -> None:
        """Keep the compact one-line slot in step with the hidden edit."""
        if self.slot is None:
            return
        value = self.path()
        name = Path(value).name if value else "NOT SET"
        self.slot.setText(f"{self._caption}    {name}")
        self.slot.setToolTip(value or f"Select the {self._caption.lower()} file")
        filled = bool(value)
        if bool(self.slot.property("filled")) != filled:
            self.slot.setProperty("filled", filled)
            style = self.slot.style()
            style.unpolish(self.slot)
            style.polish(self.slot)

    def eventFilter(self, watched, event) -> bool:
        """Accept a path dropped straight onto the compact slot."""
        if self.slot is not None and watched is self.slot:
            if event.type() in (QEvent.DragEnter, QEvent.DragMove):
                if event.mimeData().hasUrls():
                    event.acceptProposedAction()
                    return True
            elif event.type() == QEvent.Drop:
                urls = event.mimeData().urls()
                if urls:
                    path = urls[0].toLocalFile()
                    if path:
                        self.set_path(path)
                        event.acceptProposedAction()
                        return True
        return super().eventFilter(watched, event)

    def set_placeholder(self, text: str) -> None:
        self.edit.setPlaceholderText(text)

    def set_enabled(self, enabled: bool) -> None:
        self.edit.setEnabled(enabled)
        self.button.setEnabled(enabled)


# ---------------------------------------------------------------------------
# tables
# ---------------------------------------------------------------------------
class DataTable(QTableWidget):
    def __init__(self, headers: Sequence[str], parent: QWidget | None = None,
                 stretch_column: int | None = 1) -> None:
        super().__init__(0, len(headers), parent)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.horizontalHeader().setHighlightSections(False)
        self.setTextElideMode(Qt.ElideRight)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setMinimumWidth(0)
        self.set_headers(headers, stretch_column)
        BoxOutline.attach(self, tone="light", corners=True, fill=False)

    def set_headers(self, headers: Sequence[str], stretch_column: int | None = 1) -> None:
        self.setColumnCount(len(headers))
        self.setHorizontalHeaderLabels(list(headers))
        for column in range(len(headers)):
            item = self.horizontalHeaderItem(column)
            if item is not None:
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header = self.horizontalHeader()
        for column in range(len(headers)):
            if column == stretch_column:
                header.setSectionResizeMode(column, QHeaderView.Stretch)
            else:
                header.setSectionResizeMode(column, QHeaderView.ResizeToContents)

    def set_rows(self, rows: Iterable[Sequence[str]], colors: dict[int, str] | None = None) -> None:
        rows = list(rows)
        self.setRowCount(0)
        self.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for column, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                if colors and column in colors:
                    item.setForeground(QColor(colors[column]))
                self.setItem(row_index, column, item)
        self.resizeRowsToContents()

    def clear_rows(self) -> None:
        self.setRowCount(0)


class KeyValueTable(DataTable):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(("Property", "Value"), parent, stretch_column=1)
        self.horizontalHeader().setVisible(False)

    def set_items(self, items: Iterable[tuple[str, str]]) -> None:
        self.set_rows([(key, value) for key, value in items])


# ---------------------------------------------------------------------------
# step list
# ---------------------------------------------------------------------------
def _dot(color: str, size: int = 12) -> QPixmap:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(2, 2, size * 2 - 4, size * 2 - 4)
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


class StepList(QWidget):
    STATUS_COLORS = {
        "pending": "#6E6E6E",
        "running": "#FFFFFF",
        "done": "#FFFFFF",
        "failed": "#FFFFFF",
        "skipped": "#BDBDBD",
    }
    STATUS_TEXT = {
        "pending": "Pending",
        "running": "Running",
        "done": "Done",
        "failed": "Failed",
        "skipped": "Skipped",
    }

    def __init__(self, steps: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.rows: list[tuple[QLabel, QLabel, QLabel]] = []
        for index, step in enumerate(steps, start=1):
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel()
            dot.setFixedSize(12, 12)
            dot.setPixmap(_dot(self.STATUS_COLORS["pending"]))
            number = QLabel(f"{index:02d}")
            number.setObjectName("Tiny")
            number.setFixedWidth(20)
            text = QLabel(step)
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            state = QLabel(self.STATUS_TEXT["pending"])
            state.setObjectName("Tiny")
            state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(dot, 0, Qt.AlignTop)
            row.addWidget(number, 0, Qt.AlignTop)
            row.addWidget(text, 1)
            row.addWidget(state, 0, Qt.AlignTop)
            layout.addLayout(row)
            self.rows.append((dot, text, state))

    def reset(self) -> None:
        for dot, text, state in self.rows:
            dot.setPixmap(_dot(self.STATUS_COLORS["pending"]))
            text.setStyleSheet("")
            state.setText(self.STATUS_TEXT["pending"])
            state.setStyleSheet("")

    def set_status(self, index: int, status: str) -> None:
        if not 0 <= index < len(self.rows):
            return
        dot, text, state = self.rows[index]
        color = self.STATUS_COLORS.get(status, "#6E6E6E")
        dot.setPixmap(_dot(color))
        state.setText(self.STATUS_TEXT.get(status, status.title()))
        state.setStyleSheet(f"color: {color};")
        if status == "running":
            text.setStyleSheet("font-weight: 600;")
        else:
            text.setStyleSheet("")

    def set_current(self, index: int) -> None:
        for position in range(len(self.rows)):
            if position < index:
                self.set_status(position, "done")
            elif position == index:
                self.set_status(position, "running")
            else:
                self.set_status(position, "pending")

    def mark_all_done(self) -> None:
        for position in range(len(self.rows)):
            self.set_status(position, "done")


# ---------------------------------------------------------------------------
# device selector
# ---------------------------------------------------------------------------
class DeviceStrip(QWidget):
    refresh_requested = Signal()
    serial_changed = Signal(str)

    def __init__(self, label: str = "Device", kind: str = "adb",
                 compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.compact = compact
        self._placeholder = f"{label}: select device" if compact else "Select a device..."
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        caption = QLabel(label)
        caption.setObjectName("FieldLabel")
        if compact:
            caption.hide()
        layout.addWidget(caption)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(150 if compact else 260)
        self.combo.setToolTip(label)
        layout.addWidget(self.combo, 1)
        self.refresh = make_button(
            "" if compact else "Refresh", "ghost" if compact else "secondary", "refresh"
        )
        self.refresh.setToolTip("Refresh the connected device list")
        if compact:
            self.refresh.setFixedWidth(34)
        layout.addWidget(self.refresh)
        self.state = Pill("No device", "muted")
        layout.addWidget(self.state)
        self.combo.currentIndexChanged.connect(self._emit)
        self.refresh.clicked.connect(self.refresh_requested.emit)

    def _emit(self, _index: int) -> None:
        self.serial_changed.emit(self.current_serial())

    def current_serial(self) -> str:
        data = self.combo.currentData()
        return data or ""

    def set_devices(self, devices: Sequence[tuple[str, str]], state_text: str,
                    tone: str) -> None:
        previous = self.current_serial()
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem(self._placeholder, "")
        for serial, label in devices:
            self.combo.addItem(label, serial)
        if previous:
            index = self.combo.findData(previous)
            if index >= 0:
                self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self.state.set_state(state_text, tone)

    def select(self, serial: str) -> None:
        index = self.combo.findData(serial)
        if index >= 0:
            self.combo.setCurrentIndex(index)


# ---------------------------------------------------------------------------
# toast + confirmation dialog
# ---------------------------------------------------------------------------
class Toast(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(18, 18)
        layout.addWidget(self.icon)
        self.label = QLabel("")
        self.label.setObjectName("ToastText")
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.effect.setOpacity(0.0)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._fade = QPropertyAnimation(self.effect, b"opacity", self)
        self._fade.setDuration(190)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(220)
        self._slide.setEasingCurve(QEasingCurve.OutCubic)
        self._hide_after = False
        self._fade.finished.connect(self._fade_finished)

    def show_message(self, text: str, tone: str = "ok", msec: int = 4000) -> None:
        colors = {"ok": "#FFFFFF", "warn": "#BDBDBD", "error": "#FFFFFF", "info": "#A8A8A8"}
        names = {"ok": "check", "warn": "warning", "error": "warning", "info": "info"}
        self.icon.setPixmap(icons.icon(names.get(tone, "info"), colors.get(tone, "#A8A8A8"), 18).pixmap(18, 18))
        self.label.setText(text)
        parent = self.parentWidget()
        if parent:
            self.setFixedWidth(min(420, max(240, parent.width() // 3)))
            self.adjustSize()
            self._target = QPoint(
                max(24, (parent.width() - self.width()) // 2), 64
            )
        else:
            self._target = self.pos()
        self._timer.stop()
        self._fade.stop()
        self._slide.stop()
        self._hide_after = False
        self.show()
        self.raise_()
        if not _ANIMATIONS:
            self.move(self._target)
            self.effect.setOpacity(1.0)
        else:
            self.move(self._target - QPoint(0, 12))
            self.effect.setOpacity(0.0)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._slide.setStartValue(self._target - QPoint(0, 12))
            self._slide.setEndValue(self._target)
            self._fade.start()
            self._slide.start()
        self._timer.start(msec)

    def _fade_out(self) -> None:
        if not self.isVisible():
            return
        self._fade.stop()
        self._slide.stop()
        if not _ANIMATIONS:
            self.effect.setOpacity(0.0)
            self.hide()
            return
        self._hide_after = True
        self._fade.setStartValue(self.effect.opacity())
        self._fade.setEndValue(0.0)
        self._slide.setStartValue(self.pos())
        self._slide.setEndValue(self.pos() - QPoint(0, 8))
        self._fade.start()
        self._slide.start()

    def _fade_finished(self) -> None:
        if self._hide_after:
            self._hide_after = False
            self.hide()


class ConfirmDialog(QDialog):
    """Modal confirmation with an optional typed phrase."""

    def __init__(self, parent: QWidget | None, title: str, message: str,
                 confirm_text: str = "Continue", phrase: str | None = None,
                 details: Sequence[str] = (), danger: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setMaximumWidth(620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        badge = QLabel()
        badge.setPixmap(
            icons.icon("warning" if danger else "info",
                       "#FFFFFF" if danger else "#FFFFFF", 26).pixmap(26, 26)
        )
        badge.setFixedSize(34, 34)
        header.addWidget(badge, 0, Qt.AlignTop)
        title_label = QLabel(title)
        title_label.setStyleSheet("font-size: 17px; font-weight: 700;")
        title_label.setWordWrap(True)
        header.addWidget(title_label, 1)
        layout.addLayout(header)

        body = QLabel(message)
        body.setWordWrap(True)
        layout.addWidget(body)

        for item in details:
            bullet = QLabel(f"  •  {item}")
            bullet.setObjectName("Muted")
            bullet.setWordWrap(True)
            layout.addWidget(bullet)

        self.phrase_edit: QLineEdit | None = None
        self.confirm_button: QPushButton | None = None
        if phrase:
            hint = QLabel(f'Type "{phrase}" to confirm:')
            hint.setObjectName("FieldLabel")
            layout.addWidget(hint)
            self.phrase_edit = QLineEdit()
            self.phrase_edit.setPlaceholderText(phrase)
            layout.addWidget(self.phrase_edit)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = make_button("Cancel", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = make_button(confirm_text, "danger" if danger else "primary")
        confirm.clicked.connect(self.accept)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)
        self.confirm_button = confirm

        if self.phrase_edit:
            self.confirm_button.setEnabled(False)
            self.phrase_edit.textChanged.connect(
                lambda text: self.confirm_button.setEnabled(text.strip().upper() == phrase.upper())
            )

    @staticmethod
    def ask(parent: QWidget | None, title: str, message: str,
            confirm_text: str = "Continue", phrase: str | None = None,
            details: Sequence[str] = (), danger: bool = True) -> bool:
        dialog = ConfirmDialog(parent, title, message, confirm_text, phrase, details, danger)
        return dialog.exec() == QDialog.Accepted


# ---------------------------------------------------------------------------
# small display helpers
# ---------------------------------------------------------------------------
class StatCard(QFrame):
    def __init__(self, label: str, value: str = "-", hint: str = "",
                 icon_name: str = "info", accent: str = "#FFFFFF",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        tile = QLabel()
        tile.setFixedSize(38, 38)
        tile.setAlignment(Qt.AlignCenter)
        tile.setPixmap(icons.icon(icon_name, accent, 20).pixmap(20, 20))
        tile.setStyleSheet(
            f"background: {with_alpha(accent, 0.14)}; border-radius: 10px;"
        )
        layout.addWidget(tile, 0, Qt.AlignTop)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        self.label = QLabel(label.upper())
        self.label.setObjectName("StatLabel")
        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        self.value.setWordWrap(True)
        self.hint = QLabel(hint)
        self.hint.setObjectName("Tiny")
        self.hint.setWordWrap(True)
        text_layout.addWidget(self.label)
        text_layout.addWidget(self.value)
        text_layout.addWidget(self.hint)
        layout.addLayout(text_layout, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.value.setText(value or "-")
        if hint is not None:
            self.hint.setText(hint)


class ElidedLabel(QLabel):
    """Single-line label that elides in the middle and keeps a full-text tooltip."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt naming)
        self._full = "" if text is None else str(text)
        self.setToolTip(self._full)
        self._refresh()

    def full_text(self) -> str:
        return self._full

    def _refresh(self) -> None:
        width = max(0, self.width() - 2)
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideMiddle, width))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._refresh()


class WrappedLabel(QLabel):
    """Word-wrapped label that can actually shrink inside a layout."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        hint = super().minimumSizeHint()
        return QSize(24, hint.height())


class AnimatedTabBar(QTabBar):
    """Tab bar with an underline that glides to the selected tab."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._accent = QColor(_ACCENT)
        self._indicator = QRectF()
        self._from = QRectF()
        self._to = QRectF()
        self._running = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._tick)
        self._anim.finished.connect(self._finished)
        self.currentChanged.connect(self._slide_to)

    def set_accent(self, color: str) -> None:
        self._accent = QColor(color or _ACCENT)
        self.update()

    def animate_to(self, index: int) -> None:
        self._slide_to(index)

    def _tab_rect(self, index: int) -> QRectF:
        if index < 0:
            return QRectF()
        rect = self.tabRect(index)
        if not rect.isValid() or rect.width() <= 0:
            return QRectF()
        return QRectF(rect)

    def _slide_to(self, index: int) -> None:
        target = self._tab_rect(index)
        if target.isNull():
            self._indicator = QRectF()
            self.update()
            return
        if not _ANIMATIONS or not self.isVisible() or self._indicator.isNull():
            self._running = False
            self._anim.stop()
            self._indicator = target
            self.update()
            return
        self._from = QRectF(self._indicator)
        self._to = target
        self._running = True
        self._anim.stop()
        self._anim.start()

    def _tick(self, value: float) -> None:
        if not self._running:
            return
        start, end = self._from, self._to
        self._indicator = QRectF(
            start.x() + (end.x() - start.x()) * value,
            start.y(),
            start.width() + (end.width() - start.width()) * value,
            start.height(),
        )
        self.update()

    def _finished(self) -> None:
        self._running = False
        self._indicator = QRectF(self._to)

    def _snap(self) -> None:
        self._running = False
        self._anim.stop()
        self._indicator = self._tab_rect(self.currentIndex())
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._snap()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._snap()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if self._indicator.isNull() or self._indicator.width() <= 4:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = QColor(self._accent)
        color.setAlpha(235)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        width = max(4.0, self._indicator.width() - 20.0)
        rect = QRectF(self._indicator.left() + 10.0, self.height() - 3.5, width, 2.5)
        painter.drawRoundedRect(rect, 1.25, 1.25)


class ToolRow(QWidget):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(10)
        self.dot = QLabel("●")
        self.dot.setFixedWidth(12)
        self.name = QLabel(name)
        self.name.setMinimumWidth(96)
        self.path_label = ElidedLabel("Not found")
        self.path_label.setObjectName("Tiny")
        self.state = Pill("Missing", "error")
        layout.addWidget(self.dot)
        layout.addWidget(self.name)
        layout.addWidget(self.path_label, 1)
        layout.addWidget(self.state)

    def set_state(self, path: str | None, source: str) -> None:
        if path:
            self.dot.setStyleSheet("color: #FFFFFF;")
            self.path_label.setText(f"{path}   ({source})")
            self.state.set_state("Ready", "ok")
        else:
            self.dot.setStyleSheet("color: #FFFFFF;")
            self.path_label.setText("Not found in the app folder, bundled tools or PATH")
            self.state.set_state("Missing", "error")
