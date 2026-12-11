"""Global preferences, independent of connected boards and feature tabs."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QFrame, QLabel, QVBoxLayout, QWidget


class SettingsPage(QWidget):
    theme_selected = Signal(str)

    def __init__(self, theme="light", parent=None):
        super().__init__(parent)
        title = QLabel("Preferences", self)
        title.setObjectName("pageTitle")
        description = QLabel("Make NodeLink comfortable to work in.", self)
        description.setObjectName("muted")
        appearance = QFrame(self)
        appearance.setObjectName("card")
        appearance.setMaximumWidth(720)
        section = QVBoxLayout(appearance)
        section.setContentsMargins(26, 24, 26, 26)
        section.setSpacing(18)
        heading = QLabel("Appearance", appearance)
        heading.setObjectName("cardTitle")
        self.theme_combo = QComboBox(appearance)
        self.theme_combo.setAccessibleName("Color mode")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.setMinimumWidth(200)
        self.theme_combo.setMaximumWidth(280)
        form = QFormLayout()
        form.setHorizontalSpacing(28)
        form.addRow("Color mode", self.theme_combo)
        note = QLabel(
            "Changes apply immediately and are saved for your next session.", appearance
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        section.addWidget(heading)
        section.addLayout(form)
        section.addWidget(note)

        self.sections = QVBoxLayout()
        self.sections.setSpacing(18)
        self.sections.addWidget(appearance)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 30, 32, 28)
        layout.setSpacing(18)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(8)
        layout.addLayout(self.sections)
        layout.addStretch()
        self.set_theme(theme)
        self.theme_combo.activated.connect(self._theme_activated)

    def set_theme(self, theme):
        index = self.theme_combo.findData(theme)
        if index < 0:
            raise ValueError("Unknown appearance mode.")
        with QSignalBlocker(self.theme_combo):
            self.theme_combo.setCurrentIndex(index)

    def _theme_activated(self, index):
        if index >= 0:
            self.theme_selected.emit(self.theme_combo.itemData(index))
