"""Reusable presentation components for the AI experiment workflow."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from nodelink.ui.widgets import wrapped_label


def section(parent, title, subtitle=""):
    frame = QFrame(parent)
    frame.setObjectName("card")
    content = QVBoxLayout(frame)
    content.setContentsMargins(18, 16, 18, 16)
    content.setSpacing(12)
    heading = QLabel(title, frame)
    heading.setObjectName("cardTitle")
    content.addWidget(heading)
    if subtitle:
        content.addWidget(wrapped_label(subtitle, frame, role="muted"))
    return frame, content


class MetricTile(QFrame):
    def __init__(self, title, hint="", parent=None):
        super().__init__(parent)
        self.setObjectName("aiMetric")
        self.setMinimumWidth(100)
        self.title = wrapped_label(title, self, role="muted")
        self.value = QLabel("--", self)
        self.value.setObjectName("aiValue")
        self.detail = wrapped_label(hint, self, role="muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)
        for item in (self.title, self.value, self.detail):
            layout.addWidget(item)

    def set_value(self, value, detail=None):
        self.value.setText(str(value))
        if detail is not None:
            self.detail.setText(detail)


class Disclosure(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.toggle = QToolButton(self)
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.body = QWidget(self)
        self.body.hide()
        self.content = QVBoxLayout(self.body)
        self.content.setContentsMargins(0, 8, 0, 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toggle)
        layout.addWidget(self.body)
        self.toggle.toggled.connect(self._set_expanded)

    def _set_expanded(self, expanded):
        self.body.setVisible(expanded)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)


def tile_row(*tiles):
    row = QHBoxLayout()
    row.setSpacing(10)
    for tile in tiles:
        row.addWidget(tile, 1)
    return row
