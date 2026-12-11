"""One shell: remembered devices on the left, contextual feature tabs above."""

import weakref

from PySide6.QtCore import QSignalBlocker, QTimer, Slot
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QStackedWidget, QTabBar,
    QVBoxLayout, QWidget,
)

from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.ui.releases import ReleaseDownloads
from nodelink.ui.firmware import WiredFlasher
from nodelink.ui.firmware_tools import FirmwareToolsPage
from nodelink.ui.connections import ConnectionsPage
from nodelink.ui.branding import app_icon
from nodelink.ui.ai import AiStore
from nodelink.ui.sidebar import DeviceSidebar
from nodelink.ui.settings import SettingsPage
from nodelink.ui.theme import apply_theme
from nodelink.ui.workspace import DeviceWorkspace
from nodelink.ui.window_style import apply_native_window_style
from nodelink.ui.project_test_runner import ProjectTestRunner
from nodelink.ui.project_tests import ProjectTestsPanel


class MainWindow(QMainWindow):
    def __init__(self, controller, features, parent=None, *, device_store=None, preferences=None):
        super().__init__(parent)
        self.setProperty("nodelinkWindow", True)
        self.controller = controller
        self.features = tuple(features)
        self.device_store = device_store
        self.preferences = preferences
        self.known_devices = {}
        self.workspaces = {}
        self.sessions = {}
        self.releases = ReleaseDownloads(self)
        controller.releases = weakref.proxy(self.releases)
        self.ai = AiStore(self)
        controller.ai = weakref.proxy(self.ai)
        controller.session_changed.connect(self.ai.on_session)
        controller.state_changed.connect(self.ai.on_state)
        guard = weakref.WeakMethod(self._hardware_test_guard)
        self.project_tests = ProjectTestRunner(
            self, hardware_guard=lambda address: guard()(address) if guard() else "Window closed.",
        )
        controller.project_tests = weakref.proxy(self.project_tests)
        self.project_tests.finished.connect(self._project_tests_finished)
        wired_guard = weakref.WeakMethod(self._wired_guard)
        self.wired = WiredFlasher(self, guard=lambda: wired_guard()() if wired_guard() else "Window closed.")
        controller.wired = weakref.proxy(self.wired)
        self.selected_device_id = None
        self._pending_device = None
        self._page_mode = "connections"
        self._allow_close = False
        self._closing = False
        self.setWindowTitle("NodeLink")
        self.setWindowIcon(app_icon())
        self.resize(1120, 720)
        self.setMinimumSize(860, 560)

        root = QWidget(self)
        self.sidebar = DeviceSidebar(root)
        content = QWidget(root)
        self.context_header = QWidget(content)
        self.context_header.hide()
        self.device_title = QLabel("", self.context_header)
        self.device_title.setObjectName("contextTitle")
        self.connection_status = QLabel("No device selected", self.context_header)
        self.connection_status.setObjectName("connectionStatus")
        self.connection_status.hide()
        header = QHBoxLayout(self.context_header)
        header.setContentsMargins(30, 22, 30, 16)
        header.addWidget(self.device_title, 1)
        header.addWidget(self.connection_status)
        self.tabs = QTabBar(content)
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.hide()
        self.pages = QStackedWidget(content)
        self.connections = ConnectionsPage(controller, self.pages)
        self.pages.addWidget(self.connections)
        self.project_tests_page = ProjectTestsPanel(self.project_tests, self.pages)
        self.pages.addWidget(self.project_tests_page)
        app = QApplication.instance()
        theme = preferences.theme if preferences is not None else app.property("nodelinkTheme") or "light"
        if preferences is not None and app.property("nodelinkTheme") != theme:
            apply_theme(app, theme)
        self.firmware_tools = FirmwareToolsPage(self.wired, self.releases, self.pages)
        self.pages.addWidget(self.firmware_tools)
        self.settings_page = SettingsPage(theme, self.pages, releases=self.releases)
        self.pages.addWidget(self.settings_page)
        self.settings_page.theme_selected.connect(self.set_theme)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.context_header)
        layout.addWidget(self.tabs)
        layout.addWidget(self.pages, 1)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self.sidebar)
        shell.addWidget(content, 1)
        self.setCentralWidget(root)
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().showMessage("Ready â€” connect a board to begin")

        self.tabs.currentChanged.connect(self._tab_changed)
        self.sidebar.selection_changed.connect(self.select_device)
        self.sidebar.connect_requested.connect(self.show_connections)
        self.sidebar.settings_requested.connect(self.show_settings)
        self.sidebar.firmware_requested.connect(self.show_firmware_tools)
        self.sidebar.tests_requested.connect(self.show_project_tests)
        self.sidebar.reconnect_requested.connect(self._reconnect)
        self.sidebar.disconnect_requested.connect(controller.disconnect_device)
        self.connections.connect_requested.connect(self._connect)
        controller.devices_found.connect(self.on_devices)
        controller.session_changed.connect(self.on_session)
        controller.state_changed.connect(self.on_state)
        controller.operation_failed.connect(self.on_error)
        controller.scanning_changed.connect(self.on_scanning)
        controller.stopped.connect(self.on_stopped)

        if device_store is not None:
            for device in device_store.load():
                self.known_devices[device.id] = device
                self.sessions[device.id] = SessionInfo(device, SessionStatus.DISCONNECTED)
                self.sidebar.add_device(device)
            if self.known_devices:
                self.sidebar.select_device(next(iter(self.known_devices)))
                self.show_connections()

    def showEvent(self, event):
        super().showEvent(event)
        apply_native_window_style(self)

    @Slot()
    def show_connections(self):
        self._page_mode = "connections"
        self.context_header.hide()
        self.tabs.hide()
        self.pages.setCurrentWidget(self.connections)
        self.device_title.setText("")
        self.connection_status.hide()
        self.sidebar.settings_button.setChecked(False)

    @Slot()
    def show_settings(self):
        self._page_mode = "settings"
        self.context_header.show()
        self.tabs.hide()
        self.pages.setCurrentWidget(self.settings_page)
        self.device_title.setText("Settings")
        self.connection_status.hide()
        self.sidebar.settings_button.setChecked(True)

    def _wired_guard(self):
        if any(info.status in (SessionStatus.CONNECTED, SessionStatus.CONNECTING, SessionStatus.DISCONNECTING)
               for info in self.sessions.values()):
            return "Disconnect boards in NodeLink before using the debug probe."
        if self.project_tests.active or any(s.active for s in self.controller.firmware.states.values()):
            return "Wait for automated tests or firmware updates to finish."
        return ""

    @Slot()
    def show_firmware_tools(self):
        self._page_mode = "firmware_tools"
        self.context_header.show()
        self.tabs.hide()
        self.device_title.setText("J-Link Firmware")
        self.connection_status.hide()
        self.sidebar.settings_button.setChecked(False)
        self.pages.setCurrentWidget(self.firmware_tools)

    def _hardware_test_guard(self, address):
        if self.wired.active or any(s.active for s in self.controller.firmware.states.values()):
            return "Wait for firmware operations to finish before running hardware tests."
        if any(info.status in (SessionStatus.CONNECTED, SessionStatus.CONNECTING,
                               SessionStatus.DISCONNECTING) for info in self.sessions.values()):
            return "Disconnect boards in NodeLink before running hardware tests."
        return ""

    @Slot()
    def show_project_tests(self):
        self._page_mode = "project_tests"
        self.context_header.show()
        self.tabs.hide()
        self.device_title.setText("Automated tests")
        self.connection_status.hide()
        self.sidebar.settings_button.setChecked(False)
        self.pages.setCurrentWidget(self.project_tests_page)
        self.project_tests_page.refresh()

    @Slot()
    def _project_tests_finished(self):
        if self._closing:
            QTimer.singleShot(0, self.close)

    @Slot(str)
    def set_theme(self, theme):
        apply_theme(QApplication.instance(), theme)
        if self.preferences is not None:
            self.preferences.theme = theme
        self.settings_page.set_theme(theme)
        self.statusBar().showMessage(f"Appearance: {theme.title()}", 3000)

    @Slot(str)
    def select_device(self, device_id):
        if device_id not in self.sessions:
            return
        self.selected_device_id = device_id
        with QSignalBlocker(self.sidebar):
            self.sidebar.select_device(device_id)
        self._refresh_tabs(show_workspace=True)

    def _refresh_tabs(self, *, show_workspace=False):
        info = self.sessions.get(self.selected_device_id)
        page = self.workspaces.get(self.selected_device_id)
        connected = bool(info and info.status == SessionStatus.CONNECTED and page)
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        available = page.features if page else []
        if not connected:
            available = [(key, title) for key, title in available
                         if key in ("diagnostics", "ai_lab", "firmware")]
        if available:
            for feature_id, title in available:
                index = self.tabs.addTab(title)
                self.tabs.setTabData(index, feature_id)
            feature_index = next((
                index for index in range(self.tabs.count())
                if self.tabs.tabData(index) == page.current_feature
            ), 0)
            self.tabs.setCurrentIndex(feature_index)
        self.tabs.blockSignals(False)

        if show_workspace:
            self._page_mode = "device" if available else "connections"
        if self._page_mode == "firmware_tools":
            self.show_firmware_tools()
        elif self._page_mode == "project_tests":
            self.show_project_tests()
        elif self._page_mode == "settings":
            self.show_settings()
        elif self._page_mode == "connections" or not available:
            self.show_connections()
        else:
            self._tab_changed(self.tabs.currentIndex())

    @Slot(int)
    def _tab_changed(self, index):
        if index < 0:
            return
        page = self.workspaces.get(self.selected_device_id)
        info = self.sessions.get(self.selected_device_id)
        if page is None or info is None:
            return
        if info.status != SessionStatus.CONNECTED and self.tabs.tabData(index) not in ("diagnostics", "ai_lab", "firmware"):
            return
        self._page_mode = "device"
        self.sidebar.settings_button.setChecked(False)
        page.set_feature(self.tabs.tabData(index))
        self.pages.setCurrentWidget(page)
        self.tabs.show()
        self.context_header.show()
        self.device_title.setText(info.device.name)
        self.connection_status.setText(info.status.value)
        self.connection_status.setProperty("connected", info.status == SessionStatus.CONNECTED)
        self.connection_status.style().unpolish(self.connection_status)
        self.connection_status.style().polish(self.connection_status)
        self.connection_status.show()

    @Slot(str)
    def _connect(self, device_id):
        info = self.sessions.get(device_id)
        if info and info.status == SessionStatus.CONNECTED:
            self.select_device(device_id)
            return
        self._pending_device = device_id
        self.controller.connect_device(device_id)

    @Slot(object)
    def _reconnect(self, device):
        self._pending_device = device.id
        self.controller.reconnect_device(device)

    @Slot(object)
    def on_devices(self, devices):
        self.connections.on_devices(devices)

    @Slot(object)
    def on_session(self, info):
        device_id = info.device.id
        self.sessions[device_id] = info
        self.connections.on_session(info)
        self.sidebar.on_session(info)
        page = self.workspaces.get(device_id)
        if info.status == SessionStatus.CONNECTED:
            previous_feature = page.current_feature if page else None
            if page is not None:
                self.pages.removeWidget(page)
                page.deleteLater()
            page = DeviceWorkspace(info, self.controller, self.features, self.pages)
            if previous_feature:
                page.set_feature(previous_feature)
            self.workspaces[device_id] = page
            self.pages.addWidget(page)
            self.known_devices[device_id] = info.device
            if self.device_store:
                self.device_store.save(self.known_devices.values())
        elif page is not None:
            page.on_session(info)
        elif info.status in (SessionStatus.FAILED, SessionStatus.DISCONNECTED):
            # Keep connection failures inspectable even before a first successful link.
            page = DeviceWorkspace(info, self.controller, self.features, self.pages)
            self.workspaces[device_id] = page
            self.pages.addWidget(page)

        activate = (
            self.selected_device_id is None
            or (device_id == self._pending_device and info.status == SessionStatus.CONNECTED)
        )
        if activate:
            self.selected_device_id = device_id
            with QSignalBlocker(self.sidebar):
                self.sidebar.select_device(device_id)
        if self.selected_device_id == device_id:
            self._refresh_tabs(show_workspace=(
                activate and info.status == SessionStatus.CONNECTED and self._page_mode not in ("settings", "project_tests", "firmware_tools")
            ))
        if device_id == self._pending_device and info.status in (
            SessionStatus.CONNECTED, SessionStatus.DISCONNECTED, SessionStatus.FAILED
        ):
            self._pending_device = None
        self.statusBar().showMessage(f"{info.device.name}: {info.status.value}")
        self.project_tests.changed.emit()

    @Slot(str, str, object)
    def on_state(self, device_id, profile_id, state):
        info = self.sessions.get(device_id)
        if info is None or info.status != SessionStatus.CONNECTED:
            return
        page = self.workspaces.get(device_id)
        if page is not None:
            page.on_state(profile_id, state)

    @Slot(str)
    def on_error(self, message):
        self.connections.show_error(message)
        self.statusBar().showMessage(message)

    @Slot(bool)
    def on_scanning(self, active):
        self.connections.on_scanning(active)

    @Slot()
    def activate(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    @Slot()
    def on_stopped(self):
        self._allow_close = True
        if self._closing:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self.wired.active or any(s.active for s in self.controller.firmware.states.values()):
            event.ignore()
            self.statusBar().showMessage("Finish or cancel the firmware operation before closing NodeLink.")
            return
        self.releases.shutdown()
        self.ai.shutdown()
        if self.project_tests.active:
            event.ignore()
            self._closing = True
            self.setEnabled(False)
            self.project_tests.cancel()
            if not self.controller.is_stopped:
                self.controller.shutdown()
            return
        if self._allow_close or self.controller.is_stopped:
            event.accept()
            return
        event.ignore()
        if not self._closing:
            self._closing = True
            self.setEnabled(False)
            testing = any(self.controller.verifications.active(key) for key in self.sessions)
            message = ("Restoring settings and disconnecting boards..." if testing
                       else "Disconnecting boards...")
            self.statusBar().showMessage(message)
            self.controller.shutdown()
