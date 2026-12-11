"""Persistent device navigation and per-device connection actions."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from nodelink.core.contracts import SessionStatus


class DeviceSidebar(QFrame):
    selection_changed = Signal(str)
    connect_requested = Signal()
    settings_requested = Signal()
    reconnect_requested = Signal(object)
    disconnect_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("deviceSidebar")
        self.setFixedWidth(264)
        self.devices = {}
        self.sessions = {}
        self._ids = []
        self._selected = None

        brand = QLabel("NodeLink", self)
        brand.setObjectName("brand")
        subtitle = QLabel("DEVICE WORKBENCH", self)
        subtitle.setObjectName("sidebarCaption")
        self.add_button = QPushButton("+  Connect a device", self)
        self.add_button.setObjectName("sidebarPrimary")
        self.add_button.clicked.connect(self._show_connections)
        caption = QLabel("YOUR DEVICES", self)
        caption.setObjectName("sidebarCaption")
        self.device_combo = QComboBox(self)
        self.device_combo.setPlaceholderText("Select a device")
        self.device_combo.currentIndexChanged.connect(self._combo_changed)
        self.device_list = QListWidget(self)
        self.device_list.setSpacing(5)
        self.device_list.currentRowChanged.connect(self._list_changed)
        self.device_list.itemClicked.connect(self._open_device)
        self.empty_label = QLabel("Connect a board to add it here.", self)
        self.empty_label.setWordWrap(True)
        self.empty_label.setObjectName("sidebarHint")
        self.detail_label = QLabel("No device selected", self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setObjectName("sidebarHint")
        self.reconnect_button = QPushButton("Reconnect", self)
        self.disconnect_button = QPushButton("Disconnect", self)
        self.reconnect_button.clicked.connect(self._reconnect)
        self.disconnect_button.clicked.connect(self._disconnect)
        footer = QLabel("Each board has its own connection\nand feature tabs.", self)
        footer.setObjectName("sidebarHint")

        self.settings_button = QPushButton("Settings", self)
        self.settings_button.setObjectName("sidebarSettings")
        self.settings_button.setCheckable(True)
        self.settings_button.setToolTip("Open application settings")
        self.settings_button.clicked.connect(lambda: self.settings_requested.emit())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 25, 18, 22)
        layout.setSpacing(12)
        layout.addWidget(brand)
        layout.addWidget(subtitle)
        layout.addSpacing(14)
        layout.addWidget(self.add_button)
        layout.addSpacing(16)
        layout.addWidget(caption)
        layout.addWidget(self.device_combo)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.device_list, 1)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.reconnect_button)
        layout.addWidget(self.disconnect_button)
        layout.addSpacing(12)
        layout.addWidget(footer)
        layout.addSpacing(6)
        layout.addWidget(self.settings_button)
        self._actions()

    def add_device(self, device):
        self.devices[device.id] = device
        self._refresh()

    def on_session(self, info):
        self.devices[info.device.id] = info.device
        self.sessions[info.device.id] = info
        self._refresh()

    def selected_device_id(self):
        return self._selected

    def select_device(self, device_id):
        if device_id not in self._ids:
            return
        changed = self._selected != device_id
        self._selected = device_id
        index = self._ids.index(device_id)
        self.device_combo.blockSignals(True)
        self.device_list.blockSignals(True)
        self.device_combo.setCurrentIndex(index)
        self.device_list.setCurrentRow(index)
        self.device_combo.blockSignals(False)
        self.device_list.blockSignals(False)
        self._actions()
        if changed:
            self.selection_changed.emit(device_id)

    def _refresh(self):
        self._ids = sorted(self.devices, key=lambda key: (
            self.devices[key].name.casefold(), key
        ))
        self.device_combo.blockSignals(True)
        self.device_list.blockSignals(True)
        self.device_combo.clear()
        self.device_list.clear()
        for device_id in self._ids:
            device = self.devices[device_id]
            info = self.sessions.get(device_id)
            status = info.status.value if info else "Offline"
            self.device_combo.addItem(device.name, device_id)
            item = QListWidgetItem(f"{device.name}\n{status}  ·  {device.address}")
            item.setData(Qt.ItemDataRole.UserRole, device_id)
            item.setToolTip(f"{device.name}\n{device.address}\n{status}")
            self.device_list.addItem(item)
        selected = self._selected
        self.device_combo.setCurrentIndex(-1)
        self.device_list.setCurrentRow(-1)
        self.device_combo.blockSignals(False)
        self.device_list.blockSignals(False)
        self.empty_label.setVisible(not self._ids)
        if selected in self._ids:
            self.select_device(selected)
        self._actions()

    def _combo_changed(self, index):
        if 0 <= index < len(self._ids):
            self.select_device(self._ids[index])

    def _list_changed(self, row):
        if 0 <= row < len(self._ids):
            self.select_device(self._ids[row])

    def _actions(self):
        device = self.devices.get(self._selected)
        info = self.sessions.get(self._selected)
        status = info.status if info else SessionStatus.DISCONNECTED
        busy = status in (SessionStatus.CONNECTING, SessionStatus.DISCONNECTING)
        self.reconnect_button.setEnabled(device is not None and not busy
                                         and status != SessionStatus.CONNECTED)
        self.disconnect_button.setEnabled(device is not None and status in (
            SessionStatus.CONNECTING, SessionStatus.CONNECTED
        ))
        self.disconnect_button.setText(
            "Cancel connection" if status == SessionStatus.CONNECTING else "Disconnect"
        )
        if device:
            self.detail_label.setText(f"{status.value}\n{device.address}")
        else:
            self.detail_label.setText("No device selected")

    def _show_connections(self):
        self.connect_requested.emit()

    def _reconnect(self):
        device = self.devices.get(self._selected)
        if device and self.reconnect_button.isEnabled():
            self.reconnect_requested.emit(device)

    def _disconnect(self):
        if self._selected and self.disconnect_button.isEnabled():
            self.disconnect_requested.emit(self._selected)

    def _open_device(self, item):
        self.select_device(item.data(Qt.ItemDataRole.UserRole))
        self.selection_changed.emit(self._selected)
