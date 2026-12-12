"""Shared card layout and collapsed logs for both firmware screens."""
from pathlib import Path
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QPlainTextEdit, QPushButton,
    QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

def firmware_card(parent, *, spacing=18):
    """Install a scrollable, centered firmware card and return its content layout."""
    outer = QVBoxLayout(parent)
    outer.setContentsMargins(30, 24, 30, 24)
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    body = QWidget(scroll)
    layout = QVBoxLayout(body)
    layout.setContentsMargins(0, 0, 0, 0)
    card = QFrame(body)
    card.setObjectName("card")
    card.setMaximumWidth(720)
    content = QVBoxLayout(card)
    content.setContentsMargins(26, 24, 26, 24)
    content.setSpacing(spacing)
    center = QHBoxLayout()
    center.addStretch()
    center.addWidget(card, 1)
    center.addStretch()
    layout.addLayout(center)
    layout.addStretch()
    scroll.setWidget(body)
    outer.addWidget(scroll)
    return card, content


class FirmwareDetails(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.toggle = QToolButton(self)
        self.toggle.setText("Update log")
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.body = QWidget(self)
        self.body.hide()
        self.log = QPlainTextEdit(self.body)
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(90)
        self.log.setMaximumHeight(150)
        self.export = QPushButton("Export update log", self.body)
        self.export.clicked.connect(self._export)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 6, 0, 0)
        body.addWidget(self.log)
        body.addWidget(self.export)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toggle)
        layout.addWidget(self.body)
        self.toggle.toggled.connect(self.body.setVisible)

    def set_lines(self, lines):
        value = "\n".join(lines)
        if value != self.log.toPlainText():
            self.log.setPlainText(value)
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        self.export.setEnabled(bool(value))

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export update log", "firmware-update.txt", "Text (*.txt)")
        if path:
            try:
                Path(path).write_text(self.log.toPlainText() + "\n", encoding="utf-8")
            except OSError:
                self.log.appendPlainText("Couldn't save the log to that location.")

def display_version(version):
    return version.removesuffix("+0") if version else "--"
