"""Small shared Qt builders; feature-specific behavior stays in the panels."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)


def wrapped_label(text="", parent=None, *, role=None):
    label = QLabel(text, parent)
    label.setWordWrap(True)
    if role:
        label.setObjectName(role)
    return label


def button_row(*buttons):
    layout = QHBoxLayout()
    for button in buttons:
        layout.addWidget(button)
    layout.addStretch()
    return layout


def scroll_content(parent, content):
    """Put a feature's existing content inside a frameless, resizable scroll area."""
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(content)
    outer = QVBoxLayout(parent)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.addWidget(scroll)
    return scroll


def read_only_table(headers, parent, *, stretch_all=False):
    table = QTableWidget(0, len(headers), parent)
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().hide()
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    if stretch_all:
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return table


def fill_table(table, rows, *, tooltips=False):
    rows = list(rows)
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if tooltips:
                item.setToolTip(value)
            table.setItem(row, column, item)
