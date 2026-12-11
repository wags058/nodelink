"""Scrollable device navigation and per-device connection actions."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from nodelink.core.contracts import SessionStatus
from nodelink.ui.branding import app_icon


class DeviceSidebar(QFrame):
    selection_changed = Signal(str)
    connect_requested = Signal()
    settings_requested = Signal()
    firmware_requested = Signal()
    tests_requested = Signal()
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
        logo = QLabel(self)
        logo.setAccessibleName("NodeLink mascot")
        logo.setFixedSize(36, 36)
        logo.setPixmap(app_icon().pixmap(36, 36))
        branding = QHBoxLayout()
        branding.setSpacing(10)
        branding.addWidget(logo)
        branding.addWidget(brand, 1)
        self.add_button = QPushButton("+  Connect a device", self)
        self.add_button.setObjectName("sidebarPrimary")
        self.add_button.clicked.connect(self._show_connections)
        self.device_list = QListWidget(self)
        self.device_list.setAccessibleName("Connected and remembered boards")
        self.device_list.setSpacing(5)
        self.device_list.setMinimumHeight(0)
        self.device_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.device_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.device_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.device_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.device_list.currentRowChanged.connect(self._list_changed)
        self.device_list.itemClicked.connect(self._open_device)
        self.reconnect_button = QPushButton("Reconnect", self)
        self.disconnect_button = QPushButton("Disconnect", self)
        self.reconnect_button.clicked.connect(self._reconnect)
        self.disconnect_button.clicked.connect(self._disconnect)

        self.firmware_button = QPushButton("J-Link Firmware", self)
        self.firmware_button.clicked.connect(self.firmware_requested.emit)
        self.tests_button = QPushButton("Automated tests", self)
        self.tests_button.clicked.connect(self.tests_requested.emit)
        self.settings_button = QPushButton("Settings", self)
        self.settings_button.setObjectName("sidebarSettings")
        self.settings_button.setCheckable(True)
        self.settings_button.setToolTip("Open application settings")
        self.settings_button.clicked.connect(lambda: self.settings_requested.emit())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 25, 18, 22)
        layout.setSpacing(12)
        layout.addLayout(branding)
        layout.addSpacing(14)
        layout.addWidget(self.add_button)
        layout.addSpacing(8)
        layout.addWidget(self.device_list, 1)
        layout.addWidget(self.reconnect_button)
        layout.addWidget(self.disconnect_button)
        layout.addSpacing(6)
        layout.addWidget(self.firmware_button)
        layout.addWidget(self.tests_button)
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
        with QSignalBlocker(self.device_list):
            self.device_list.setCurrentRow(index)
            self.device_list.scrollToItem(self.device_list.item(index))
        self._actions()
        if changed:
            self.selection_changed.emit(device_id)

    def _refresh(self):
        ids = sorted(self.devices, key=lambda key: (
            self.devices[key].name.casefold(), key
        ))
        scroll = self.device_list.verticalScrollBar().value()
        with QSignalBlocker(self.device_list):
            if ids != self._ids:
                self._ids = ids
                self.device_list.clear()
                for device_id in ids:
                    item = QListWidgetItem()
                    item.setData(Qt.ItemDataRole.UserRole, device_id)
                    self.device_list.addItem(item)
            for index, device_id in enumerate(ids):
                device = self.devices[device_id]
                info = self.sessions.get(device_id)
                status = info.status.value if info else "Offline"
                item = self.device_list.item(index)
                item.setText(f"{device.name}\n{status}  \u00b7  {device.address}")
                item.setToolTip(f"{device.name}\n{device.address}\n{status}")
            if self._selected in ids:
                self.device_list.setCurrentRow(ids.index(self._selected))
            else:
                self._selected = None
                self.device_list.setCurrentRow(-1)
            self.device_list.doItemsLayout()
            self.device_list.verticalScrollBar().setValue(scroll)
        self._actions()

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
