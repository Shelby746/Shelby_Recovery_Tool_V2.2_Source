"""Operation console: function header, live log and elapsed clock."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)

from core import paths

from . import icons
from .widgets import BoxOutline

KIND_COLORS = {
    "info": "#CDCDCD",
    "out": "#F2F2F2",
    "err": "#FFFFFF",
    "ok": "#FFFFFF",
    "warn": "#BDBDBD",
    "error": "#FFFFFF",
    "step": "#FFFFFF",
    "cmd": "#8A8A8A",
}


def _clock_text(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class ConsolePanel(QFrame):
    cancel_requested = Signal()
    export_requested = Signal()

    def __init__(self, mono_family: str = "Consolas", mono_size: int = 10,
                 max_lines: int = 6000, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ConsolePanel")
        BoxOutline.attach(self, tone="light", corners=True, fill=False)
        self.max_lines = max(500, int(max_lines))
        self._function = "RecoveryTool"
        self._operation = ""
        self._started: float | None = None
        self._elapsed = 0.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("ShelbyFunction")
        header.setFixedHeight(36)
        head = QHBoxLayout(header)
        head.setContentsMargins(9, 0, 6, 0)
        head.setSpacing(5)

        prefix = QLabel("FUNCTION:")
        prefix.setObjectName("ShelbyFunctionLabel")
        head.addWidget(prefix)
        self.function_name = QLabel(self._function)
        self.function_name.setObjectName("ShelbyFunctionName")
        self.function_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        head.addWidget(self.function_name, 1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search log")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.returnPressed.connect(self._find_next)
        self.search.textChanged.connect(lambda _: self._reset_search())
        self.search.setVisible(False)
        head.addWidget(self.search, 1)

        def icon_button(name: str, tip: str, slot, color: str = "#B8B8B8") -> QPushButton:
            button = QPushButton()
            button.setObjectName("GhostBtn")
            button.setIcon(icons.icon(name, color, 15))
            button.setIconSize(QSize(15, 15))
            button.setToolTip(tip)
            button.setFixedSize(26, 26)
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(slot)
            BoxOutline.attach(button, tone="light", corners=False)
            head.addWidget(button)
            return button

        self.search_button = icon_button("search", "Search the log (Ctrl+F)", self.toggle_search)
        icon_button("copy", "Copy the whole log to the clipboard", self.copy_all)
        icon_button("export", "Save the log to a file (Ctrl+E)", self.export_requested.emit)
        icon_button("trash", "Clear the log (Ctrl+L)", self.clear_console)
        self.cancel_button = icon_button(
            "stop", "Cancel the running operation", self.cancel_requested.emit, "#FFFFFF"
        )
        self.cancel_button.setEnabled(False)
        layout.addWidget(header)

        self.view = QTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setAcceptRichText(False)
        self.view.setUndoRedoEnabled(False)
        self.view.setLineWrapMode(QTextEdit.NoWrap)
        self.view.document().setMaximumBlockCount(self.max_lines)
        self.view.setFont(QFont(mono_family, mono_size))
        layout.addWidget(self.view, 1)

        self.empty_label = QFrame(self.view.viewport())
        self.empty_label.setObjectName("ConsoleEmpty")
        self.empty_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        empty_layout = QVBoxLayout(self.empty_label)
        empty_layout.setContentsMargins(12, 12, 12, 12)
        empty_layout.setSpacing(12)
        empty_layout.addStretch(1)
        self.empty_mark = QLabel(self.empty_label)
        self.empty_mark.setPixmap(icons.watermark_pixmap(172))
        self.empty_mark.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_mark, 0, Qt.AlignHCenter)
        empty_text = QLabel("No operation output yet.")
        empty_text.setObjectName("ConsoleEmptyText")
        empty_text.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_text)
        empty_layout.addStretch(1)
        self.empty_label.hide()
        self.view.viewport().installEventFilter(self)

        footer = QFrame()
        footer.setObjectName("ElapsedBar")
        footer.setFixedHeight(28)
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(9, 0, 9, 0)
        foot.setSpacing(8)
        self.elapsed_label = QLabel("Elapsed Time : 00:00:00")
        self.elapsed_label.setObjectName("ElapsedText")
        foot.addWidget(self.elapsed_label)
        foot.addStretch(1)
        self.state_label = QLabel("Idle")
        self.state_label.setObjectName("ElapsedText")
        foot.addWidget(self.state_label)
        layout.addWidget(footer)

        self._clock = QTimer(self)
        self._clock.setInterval(200)
        self._clock.timeout.connect(self._tick)
        self._search_cursor: QTextCursor | None = None
        self._last_search = ""

    # -- output ----------------------------------------------------------
    def log(self, kind: str, text: str) -> None:
        color = QColor(KIND_COLORS.get(kind, "#F2F2F2"))
        scrollbar = self.view.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 4

        cursor = QTextCursor(self.view.document())
        cursor.movePosition(QTextCursor.End)
        if not self.view.document().isEmpty():
            cursor.insertBlock()

        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        stamp_format = QTextCharFormat()
        stamp_format.setForeground(QColor("#6E6E6E"))
        cursor.insertText(f"[{stamp}] ", stamp_format)

        text_format = QTextCharFormat()
        text_format.setForeground(color)
        if kind == "step":
            text_format.setFontWeight(QFont.Bold)
        cursor.insertText(text, text_format)
        self.empty_label.hide()

        if at_bottom:
            scrollbar.setValue(scrollbar.maximum())

    def log_lines(self, kind: str, text: str) -> None:
        for line in str(text).splitlines() or [""]:
            self.log(kind, line)

    def command(self, text: str) -> None:
        self.log("cmd", f"> {text}")

    # -- function / elapsed ----------------------------------------------
    def set_function(self, name: str) -> None:
        self._function = name or "ShelbyTool"
        self._operation = ""
        if self._started is None:
            self.function_name.setText(self._function)

    def set_operation(self, name: str, running: bool) -> None:
        if running:
            self._operation = name or self._function
            self.function_name.setText(self._operation)
            self._started = time.monotonic()
            self._elapsed = 0.0
            self.elapsed_label.setText("Elapsed Time : 00:00:00")
            self.state_label.setText("Running")
            self.state_label.setStyleSheet("color: #FFFFFF;")
            self.cancel_button.setEnabled(True)
            self._clear_selection()
            self._clock.start()
        else:
            self._freeze_clock()
            if name and not self._operation:
                self._operation = name
            self.function_name.setText(self._function)
            self.state_label.setText("Ready" if name else "Idle")
            self.state_label.setStyleSheet("color: #6E6E6E;")
            self.cancel_button.setEnabled(False)

    def set_phase(self, text: str) -> None:
        """Show the live phase (partition N of M, reboot) in the footer."""
        if self._started is None:
            return
        self.state_label.setText(text or "Running")
        self.state_label.setStyleSheet("color: #FFFFFF;")

    def begin_cancel(self) -> None:
        """Stop pressed: show the pending state instead of looking stuck."""
        self.cancel_button.setEnabled(False)
        self.state_label.setText("Cancelling")
        self.state_label.setStyleSheet("color: #BDBDBD;")
        if self._operation:
            self.function_name.setText(f"{self._operation} - cancelling")
        self._clear_selection()

    def finish_operation(self, record) -> None:
        """Name the operation that just ran and freeze the clock."""
        self._freeze_clock()
        self._clear_selection()
        name = getattr(record, "name", "") or self._operation
        if name:
            self._operation = name
            self.function_name.setText(name)
        if getattr(record, "success", False):
            status = "Complete"
        elif getattr(record, "cancelled", False):
            status = "Cancelled"
        else:
            status = "Failed"
        self.state_label.setText(status)
        self.state_label.setStyleSheet("color: #6E6E6E;")
        self.cancel_button.setEnabled(False)

    def _clear_selection(self) -> None:
        cursor = self.view.textCursor()
        if cursor.hasSelection():
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.End)
            self.view.setTextCursor(cursor)

    def set_idle(self) -> None:
        self._freeze_clock()
        self._operation = ""
        self.function_name.setText(self._function)
        self.state_label.setText("Idle")
        self.state_label.setStyleSheet("color: #6E6E6E;")
        self.cancel_button.setEnabled(False)

    def _freeze_clock(self) -> None:
        if self._started is not None:
            self._elapsed += time.monotonic() - self._started
            self._started = None
        self._clock.stop()
        self.elapsed_label.setText(f"Elapsed Time : {_clock_text(self._elapsed)}")

    def _tick(self) -> None:
        if self._started is None:
            return
        seconds = self._elapsed + (time.monotonic() - self._started)
        self.elapsed_label.setText(f"Elapsed Time : {_clock_text(seconds)}")

    # -- actions ---------------------------------------------------------
    def toggle_search(self) -> None:
        visible = not self.search.isVisible()
        self.search.setVisible(visible)
        if visible:
            self.search.setFocus()
        else:
            self.search.clear()

    def focus_search(self) -> None:
        if not self.search.isVisible():
            self.search.setVisible(True)
        self.search.setFocus()
        self.search.selectAll()

    def clear_console(self) -> None:
        self.view.clear()
        self._sync_empty()

    def _sync_empty(self) -> None:
        self.empty_label.setVisible(self.view.document().isEmpty())
        if self.empty_label.isVisible():
            self.empty_label.setGeometry(self.view.viewport().rect())
            self.empty_label.raise_()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is self.view.viewport() and event.type() == QEvent.Resize:
            self._sync_empty()
        return super().eventFilter(watched, event)

    def copy_all(self) -> None:
        QApplication.clipboard().setText(self.view.toPlainText())

    def export(self, parent: QWidget | None = None) -> Path | None:
        default = paths.default_logs_dir() / f"console_{datetime.now():%Y%m%d_%H%M%S}.txt"
        filename, _ = QFileDialog.getSaveFileName(
            parent, "Export console log", str(default), "Text files (*.txt);;All files (*.*)"
        )
        if not filename:
            return None
        target = Path(filename)
        try:
            target.write_text(self.view.toPlainText(), encoding="utf-8", newline="\n")
        except OSError as exc:
            self.log("error", f"Could not save the log: {exc}")
            return None
        self.log("ok", f"Console exported: {target}")
        return target

    def _reset_search(self) -> None:
        self._last_search = ""
        self._search_cursor = None
        self.view.setExtraSelections([])

    def _find_next(self) -> None:
        needle = self.search.text()
        if not needle:
            return
        if needle != self._last_search:
            self._last_search = needle
            self._search_cursor = QTextCursor(self.view.document())
        found = self.view.find(needle)
        if not found:
            cursor = QTextCursor(self.view.document())
            cursor.movePosition(QTextCursor.Start)
            self.view.setTextCursor(cursor)
            found = self.view.find(needle)
        if not found:
            self.search.setStyleSheet("border-color: #FFFFFF;")
        else:
            self.search.setStyleSheet("")
        self._search_cursor = self.view.textCursor()
