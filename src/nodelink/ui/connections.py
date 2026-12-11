"""A discovery page; saved and connected devices live in the sidebar."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from nodelink.core.contracts import SessionStatus


class ConnectionsPage(QWidget):
    connect_requested = Signal(str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.devices = {}
        self.sessions = {}
        self._scanning = False
        self._open_results = False

        title = QLabel("Connect a device", self)
        title.setObjectName("pageTitle")
        description = QLabel(
            "Find a nearby board and connect to it.\n"
            "Connected and remembered boards stay in the sidebar.", self
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        card = QFrame(self)
        card.setObjectName("card")
        card.setMaximumWidth(720)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 26, 28, 28)
        card_layout.setSpacing(16)
        card_title = QLabel("Nearby devices", card)
        card_title.setObjectName("cardTitle")
        self.scan_button = QPushButton("Scan for devices", card)
        self.scan_button.setObjectName("primary")
        self.scan_button.clicked.connect(self._scan)
        heading = QHBoxLayout()
        heading.addWidget(card_title)
        heading.addStretch()
        heading.addWidget(self.scan_button)
        self.device_combo = QComboBox(card)
        self.device_combo.setEditable(True)
        self.device_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.device_combo.setPlaceholderText("Scan, then select a device")
        self.device_combo.lineEdit().setPlaceholderText("Scan, then select a device")
        self.device_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        completer = self.device_combo.completer()
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.device_combo.currentIndexChanged.connect(self._update_actions)
        self.device_combo.editTextChanged.connect(self._update_actions)
        self.selection_note = QLabel(
            "This device is already connected. Select it in the sidebar.", card
        )
        self.selection_note.setObjectName("muted")
        self.selection_note.setWordWrap(True)
        self.selection_note.hide()
        self.summary = QLabel("Ready to scan for Bluetooth LE devices.", card)
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.connect_button = QPushButton("Connect", card)
        self.connect_button.setObjectName("primary")
        self.connect_button.clicked.connect(self._connect)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self.connect_button)
        card_layout.addLayout(heading)
        card_layout.addWidget(self.device_combo)
        card_layout.addWidget(self.selection_note)
        card_layout.addWidget(self.summary)
        card_layout.addLayout(actions)
        self.error_label = QLabel(self)
        self.error_label.setObjectName("errorMessage")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        note = QLabel(
            "Select a connected board on the left to view its information.\n"
            "Its compatible features appear as tabs across the top.", self
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 30, 32, 28)
        layout.setSpacing(18)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(8)
        layout.addWidget(card)
        layout.addWidget(self.error_label)
        layout.addWidget(note)
        layout.addStretch()
        self._update_actions()

    def selected_device_id(self):
        index = self.device_combo.currentIndex()
        if index < 0 or self.device_combo.currentText() != self.device_combo.itemText(index):
            return None
        return self.device_combo.itemData(index)

    def _scan(self):
        self.error_label.hide()
        self._open_results = True
        self.controller.scan()

    def _connect(self):
        device_id = self.selected_device_id()
        if device_id and self.connect_button.isEnabled():
            self.error_label.hide()
            self.connect_requested.emit(device_id)

    def on_devices(self, devices):
        selected = self.selected_device_id()
        self.devices = {device.id: device for device in devices}
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for device in sorted(devices, key=lambda item: (item.name.casefold(), item.id)):
            self.device_combo.addItem(f"{device.name}  ·  {device.address}", device.id)
        index = self.device_combo.findData(selected) if selected else 0
        self.device_combo.setCurrentIndex(index if self.device_combo.count() else -1)
        self.device_combo.blockSignals(False)
        self.summary.setText(
            f"{len(devices)} device(s) found. Select one from the dropdown."
            if devices else "No devices found. Check that the board is advertising and scan again."
        )
        self._update_actions()

    def on_session(self, info):
        self.sessions[info.device.id] = info
        self._update_actions()

    def on_scanning(self, active):
        self._scanning = active
        self.scan_button.setEnabled(not active)
        self.scan_button.setText("Scanning…" if active else "Scan for devices")
        if active:
            self.summary.setText("Looking for nearby Bluetooth LE devices…")
        elif self._open_results:
            self._open_results = False
            if self.device_combo.count() and self.isVisible():
                self.device_combo.showPopup()
        self._update_actions()

    def show_error(self, message):
        self.error_label.setText(message)
        self.error_label.show()

    def _update_actions(self, *_):
        device_id = self.selected_device_id()
        info = self.sessions.get(device_id)
        status = info.status if info else SessionStatus.DISCONNECTED
        connected = status == SessionStatus.CONNECTED
        self.connect_button.setVisible(not connected)
        self.selection_note.setVisible(connected)
        self.connect_button.setEnabled(
            device_id is not None and not self._scanning
            and status not in (
                SessionStatus.CONNECTING, SessionStatus.CONNECTED, SessionStatus.DISCONNECTING
            )
        )