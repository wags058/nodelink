import time

import pytest
from PySide6.QtCore import QObject, Qt, Signal, QCoreApplication
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import DeviceInfo, SessionInfo, SessionStatus, TransportDefinition
from nodelink.ui.preferences import DeviceStore
from PySide6.QtCore import QSettings
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.ui.controller import AppController
from nodelink.ui.firmware import FirmwareStore
from nodelink.ui.diagnostics import DiagnosticsStore
from nodelink.ui.verification import VerificationStore
from uuid import uuid4
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport

pytestmark = pytest.mark.gui


class FakeController(QObject):
    devices_found = Signal(object)
    session_changed = Signal(object)
    state_changed = Signal(str, str, object)
    diagnostic_event = Signal(object)
    operation_failed = Signal(str)
    scanning_changed = Signal(bool)
    stopped = Signal()

    def __init__(self):
        super().__init__()
        self.firmware = FirmwareStore(self)
        self.session_changed.connect(self.firmware.on_session)
        self.state_changed.connect(self.firmware.on_state)
        self.diagnostics = DiagnosticsStore(self)
        self.diagnostic_event.connect(self.diagnostics.record)
        self.verifications = VerificationStore(self)
        self.is_stopped = False
        self.calls = []

    def scan(self):
        self.calls.append(("scan",))

    def connect_device(self, device_id):
        self.calls.append(("connect", device_id))

    def reconnect_device(self, device):
        self.calls.append(("reconnect", device.id))

    def disconnect_device(self, device_id):
        self.calls.append(("disconnect", device_id))

    def send_command(self, *args):
        self.calls.append(("command", *args))

    def send_commands(self, device_id, profile_id, payloads):
        self.calls.append(("commands", device_id, profile_id, tuple(payloads)))

    def start_verification(self, device_id, options):
        if self.verifications.begin(device_id, uuid4().hex):
            self.calls.append(("verify", device_id, options))

    def cancel_verification(self, device_id):
        self.calls.append(("cancel_verify", device_id))

    def shutdown(self):
        self.is_stopped = True
        self.stopped.emit()


def qt_wait(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Timed out waiting for GUI state")
        QCoreApplication.processEvents()
        time.sleep(0.01)


def test_connection_buttons_route_to_selected_board(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        window.show()
        controller.devices_found.emit(FakeTransport().devices)
        QTest.mouseClick(window.connections.scan_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.connections.connect_button, Qt.MouseButton.LeftButton)
        assert controller.calls == [("scan",), ("connect", "fake:a")]
    finally:
        window.close()
        qapp.processEvents()


def test_feature_tabs_and_state_are_isolated_per_board(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    a, b = FakeTransport().devices
    capabilities = frozenset({"lumaseq.state", "lumaseq.commands"})
    try:
        controller.session_changed.emit(SessionInfo(
            a, SessionStatus.CONNECTED, capabilities, ("lumaseq",)
        ))
        controller.session_changed.emit(SessionInfo(
            b, SessionStatus.CONNECTED, capabilities, ("lumaseq",)
        ))
        controller.state_changed.emit(
            a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 200, 1)
        )
        controller.state_changed.emit(
            b.id, "lumaseq", SequencerState(SequencerMode.PAIRS, False, 500, 1)
        )
        assert window.workspaces[a.id].panels["lumaseq"].interval_label.text() == "200 ms"
        assert window.workspaces[b.id].panels["lumaseq"].interval_label.text() == "500 ms"
        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        assert window.workspaces[a.id].panels["lumaseq"].interval_label.text() == "--"
        assert window.workspaces[b.id].panels["lumaseq"].interval_label.text() == "500 ms"
    finally:
        window.close()
        qapp.processEvents()


def test_unknown_profile_gets_generic_overview_and_diagnostics(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    device = FakeTransport().devices[0]
    try:
        controller.session_changed.emit(SessionInfo(device, SessionStatus.CONNECTED))
        assert set(window.workspaces[device.id].panels) == {"overview", "diagnostics"}
    finally:
        window.close()
        qapp.processEvents()


def test_real_qt_worker_bridge_scans_connects_and_stops(qapp):
    transport = FakeTransport()
    _, profiles, features = load_extensions()
    controller = AppController(
        [TransportDefinition("fake", lambda: transport)], profiles
    )
    window = MainWindow(controller, features)
    try:
        window.show()
        QTest.mouseClick(window.connections.scan_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: (
            window.connections.device_combo.count() == 2
            and window.connections.scan_button.isEnabled()
        ))
        assert window.connections.device_combo.view().isVisible()
        window.connections.device_combo.hidePopup()
        QTest.mouseClick(window.connections.connect_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: (
            "fake:a" in window.workspaces
            and window.workspaces["fake:a"].panels["lumaseq"].interval_label.text() == "200 ms"
        ))
        window.tabs.setCurrentIndex(1)
        QTest.mouseClick(window.sidebar.add_button, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.connections
        window.connections.device_combo.setCurrentIndex(
            window.connections.device_combo.findData("fake:b")
        )
        QTest.mouseClick(window.connections.connect_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: (
            "fake:b" in window.workspaces
            and window.workspaces["fake:b"].panels["lumaseq"].interval_label.text() == "500 ms"
        ))
        assert window.sessions["fake:a"].status == SessionStatus.CONNECTED
        assert window.selected_device_id == "fake:b"
        assert window.pages.currentWidget() is window.workspaces["fake:b"]
        assert not controller.is_stopped
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
    assert transport.connections["fake:a"].closed


def test_typed_dropdown_text_does_not_connect_a_different_board(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        controller.devices_found.emit(FakeTransport().devices)
        window.connections.device_combo.setCurrentIndex(1)
        assert window.connections.selected_device_id() == "fake:b"
        window.connections.device_combo.setEditText("missing")
        assert window.connections.selected_device_id() is None
        assert not window.connections.connect_button.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_sidebar_selection_and_feature_tabs_follow_one_board(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    a, b = FakeTransport().devices
    capabilities = frozenset({"lumaseq.state"})
    try:
        assert window.tabs.count() == 0
        assert window.tabs.isHidden()
        for device in (a, b):
            controller.session_changed.emit(SessionInfo(
                device, SessionStatus.CONNECTED, capabilities, ("lumaseq",)
            ))
        window.select_device(b.id)
        assert window.sidebar.selected_device_id() == b.id
        window.tabs.setCurrentIndex(1)
        assert window.tabs.tabText(1) == "LumaSeq"
        assert window.pages.currentWidget() is window.workspaces[b.id]
        window.show_connections()
        assert window.pages.currentWidget() is window.connections
        assert window.sessions[b.id].status == SessionStatus.CONNECTED

        window.sidebar.device_list.setCurrentRow(0)
        assert window.selected_device_id == a.id
        assert window.sidebar.device_list.currentRow() == 0
        assert window.tabs.tabText(window.tabs.currentIndex()) == "Overview"
        window.sidebar.device_list.setCurrentRow(1)
        assert window.selected_device_id == b.id
        assert window.tabs.tabText(window.tabs.currentIndex()) == "LumaSeq"
        assert window.workspaces[b.id].current_feature == "lumaseq"

        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        assert window.selected_device_id == b.id
        assert window.tabs.count() == 3
        window.select_device(a.id)
        assert window.tabs.count() == 1
        assert window.tabs.tabText(0) == "Diagnostics"
        assert window.pages.currentWidget() is window.workspaces[a.id]
        assert window.sidebar.reconnect_button.isEnabled()
        assert not window.sidebar.disconnect_button.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_remembered_device_reconnects_from_sidebar_after_restart(qapp, tmp_path):
    a = FakeTransport().devices[0]
    store = DeviceStore(QSettings(str(tmp_path / "devices.ini"), QSettings.Format.IniFormat))
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2], device_store=store)
    controller.session_changed.emit(SessionInfo(a, SessionStatus.CONNECTED))
    window.close()
    qapp.processEvents()

    next_controller = FakeController()
    next_window = MainWindow(next_controller, load_extensions()[2], device_store=store)
    try:
        assert next_window.sessions[a.id].status == SessionStatus.DISCONNECTED
        assert next_window.sidebar.selected_device_id() == a.id
        assert next_window.tabs.count() == 0
        assert next_controller.calls == []
        QTest.mouseClick(next_window.sidebar.reconnect_button, Qt.MouseButton.LeftButton)
        assert next_controller.calls == [("reconnect", a.id)]
        next_controller.session_changed.emit(SessionInfo(a, SessionStatus.CONNECTING))
        assert not next_window.sidebar.reconnect_button.isEnabled()
        QTest.mouseClick(next_window.sidebar.disconnect_button, Qt.MouseButton.LeftButton)
        assert next_controller.calls[-1] == ("disconnect", a.id)
    finally:
        next_window.close()
        qapp.processEvents()


def test_all_workspaces_and_feature_panels_belong_to_one_window(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        window.show()
        for device in FakeTransport().devices:
            controller.session_changed.emit(SessionInfo(
                device, SessionStatus.CONNECTED, frozenset({"lumaseq.state"}), ("lumaseq",)
            ))
        for workspace in window.workspaces.values():
            assert workspace.window() is window
            for panel in workspace.panels.values():
                assert panel.window() is window
        visible_windows = [widget for widget in qapp.topLevelWidgets()
                           if widget.isVisible() and widget.isWindow()]
        assert visible_windows == [window]
    finally:
        window.close()
        qapp.processEvents()


def test_already_connected_device_has_no_redundant_connect_action(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    a = FakeTransport().devices[0]
    try:
        window.show()
        controller.devices_found.emit([a])
        controller.session_changed.emit(SessionInfo(a, SessionStatus.CONNECTED))
        QTest.mouseClick(window.sidebar.add_button, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.connections
        assert window.connections.connect_button.isHidden()
        assert not window.connections.connect_button.isEnabled()
        assert not window.connections.selection_note.isHidden()
        assert controller.calls == []
        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        assert not window.connections.connect_button.isHidden()
        assert window.connections.connect_button.text() == "Connect"
        assert window.connections.connect_button.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_add_device_opens_discovery_and_clicking_selected_board_returns(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    a, b = FakeTransport().devices
    capabilities = frozenset({"lumaseq.state"})
    try:
        window.show()
        for device in (a, b):
            controller.session_changed.emit(SessionInfo(
                device, SessionStatus.CONNECTED, capabilities, ("lumaseq",)
            ))
        window.select_device(a.id)
        window.tabs.setCurrentIndex(1)
        assert window.pages.currentWidget() is window.workspaces[a.id]
        assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == [
            "Overview", "LumaSeq", "Diagnostics"
        ]

        QTest.mouseClick(window.sidebar.add_button, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.connections
        assert window.tabs.isHidden()
        assert window.sessions[a.id].status == SessionStatus.CONNECTED
        assert window.sessions[b.id].status == SessionStatus.CONNECTED
        assert controller.calls == []
        QTest.mouseClick(window.connections.scan_button, Qt.MouseButton.LeftButton)
        assert controller.calls == [("scan",)]

        # A background connection update must not replace the discovery page.
        controller.session_changed.emit(SessionInfo(
            a, SessionStatus.CONNECTED, capabilities, ("lumaseq",)
        ))
        assert window.pages.currentWidget() is window.connections
        assert window.tabs.isHidden()

        item = window.sidebar.device_list.currentItem()
        QTest.mouseClick(
            window.sidebar.device_list.viewport(), Qt.MouseButton.LeftButton,
            pos=window.sidebar.device_list.visualItemRect(item).center(),
        )
        assert window.pages.currentWidget() is window.workspaces[a.id]
        assert not window.tabs.isHidden()
        assert window.tabs.tabText(window.tabs.currentIndex()) == "LumaSeq"
        window.tabs.setCurrentIndex(0)
        assert window.tabs.tabText(0) == "Overview"
        assert window.workspaces[a.id].current_feature == "overview"
    finally:
        window.close()
        qapp.processEvents()


def test_sidebar_scrollbar_appears_only_for_overflow_and_updates_preserve_position(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.resize(860, 560)
    devices = [DeviceInfo(f"fake:{index:02}", f"Board {index:02}", f"ADDRESS-{index:02}", "fake")
               for index in range(10)]
    try:
        window.show()
        controller.session_changed.emit(SessionInfo(devices[0], SessionStatus.CONNECTED))
        qapp.processEvents()
        device_list = window.sidebar.device_list
        scrollbar = device_list.verticalScrollBar()
        assert not scrollbar.isVisible()
        for device in devices[1:]:
            controller.session_changed.emit(SessionInfo(device, SessionStatus.CONNECTED))
        qapp.processEvents()
        assert scrollbar.isVisible()
        assert scrollbar.maximum() > 0
        scrollbar.setValue(scrollbar.maximum())
        qapp.processEvents()
        previous_scroll = scrollbar.value()
        selected = window.sidebar.selected_device_id()

        controller.session_changed.emit(SessionInfo(devices[1], SessionStatus.DISCONNECTED))
        qapp.processEvents()
        assert scrollbar.value() == previous_scroll
        assert window.sidebar.selected_device_id() == selected

        item = device_list.item(device_list.count() - 1)
        QTest.mouseClick(device_list.viewport(), Qt.MouseButton.LeftButton,
                         pos=device_list.visualItemRect(item).center())
        assert window.selected_device_id == devices[-1].id
        assert window.pages.currentWidget() is window.workspaces[devices[-1].id]
        QTest.mouseClick(window.sidebar.disconnect_button, Qt.MouseButton.LeftButton)
        assert controller.calls[-1] == ("disconnect", devices[-1].id)
        assert window.sidebar.settings_button.isVisible()
    finally:
        window.close()
        qapp.processEvents()
