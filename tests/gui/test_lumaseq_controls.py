import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.protocols.lumaseq import (
    SequencerMode,
    SequencerState,
)
from nodelink.ui.controller import AppController
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait

pytestmark = pytest.mark.gui
CAPABILITIES = frozenset({"lumaseq.state", "lumaseq.commands"})


@pytest.fixture
def control_window(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        yield window, controller
    finally:
        window.close()
        qapp.processEvents()


def attach(window, controller, device, *, capabilities=CAPABILITIES, state=None):
    controller.session_changed.emit(
        SessionInfo(device, SessionStatus.CONNECTED, capabilities, ("lumaseq",))
    )
    panel = window.workspaces[device.id].panels["lumaseq"]
    if state is not None:
        controller.state_changed.emit(device.id, "lumaseq", state)
    return panel


def test_controls_wait_for_initial_state_and_are_cleared_on_disconnect(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a)
    controls = panel.controls
    assert not controls.mode_combo.isEnabled()
    assert not controls.speed_combo.isEnabled()
    assert not controls.start_button.isEnabled()
    assert not controls.stop_button.isEnabled()

    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, False, 200, 1)
    )
    assert controls.mode_combo.isEnabled()
    assert controls.speed_combo.isEnabled()
    assert controls.start_button.isEnabled()
    assert not controls.stop_button.isEnabled()

    controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
    assert not controls.start_button.isEnabled()
    assert not controls.mode_combo.isEnabled()
    assert controls.mode_combo.currentIndex() == -1
    assert panel.running_label.text() == "--"
    assert controller.calls == []


def test_buttons_target_their_board_and_wait_for_reported_state(control_window):
    window, controller = control_window
    a, b = FakeTransport().devices
    attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, True, 200, 1))
    panel = attach(window, controller, b, state=SequencerState(SequencerMode.PAIRS, False, 500, 1))
    window.select_device(b.id)
    window.tabs.setCurrentIndex(1)

    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    assert controller.calls == [
        (
            "commands",
            b.id,
            "lumaseq",
            (
                bytes([1, 1, 0]),
                bytes([3, 244, 1]),
                bytes([2, 1, 0]),
            ),
        )
    ]
    assert panel.running_label.text() == "Stopped"

    controller.state_changed.emit(
        b.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 500, 2)
    )
    assert panel.running_label.text() == "Running"
    assert panel.controls.start_button.isEnabled()
    QTest.mouseClick(panel.controls.stop_button, Qt.MouseButton.LeftButton)
    assert controller.calls[-1] == ("command", b.id, "lumaseq", bytes([2, 0, 0]))
    assert window.workspaces[a.id].panels["lumaseq"].running_label.text() == "Running"


def test_dropdown_selections_send_nothing_until_start(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, False, 200, 1))
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    assert controller.calls == []
    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    assert controller.calls == [
        (
            "commands",
            a.id,
            "lumaseq",
            (
                bytes([1, 1, 0]),
                bytes([3, 44, 1]),
                bytes([2, 1, 0]),
            ),
        )
    ]
    assert panel.mode_label.text() == "Chase"
    assert panel.interval_label.text() == "200 ms"
    assert panel.running_label.text() == "Stopped"


def test_board_notifications_update_controls_without_echoing_commands(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, False, 200, 1))
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 1000, 2)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.PAIRS)
    assert panel.controls.speed_combo.currentData() == 1000
    assert panel.controls.start_button.isEnabled()
    assert panel.controls.stop_button.isEnabled()
    assert controller.calls == []


def test_read_only_profile_does_not_enable_commands(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(
        window,
        controller,
        a,
        capabilities=frozenset({"lumaseq.state"}),
        state=SequencerState(SequencerMode.CHASE, True, 200, 1),
    )
    assert panel.running_label.text() == "Running"
    assert not panel.controls.mode_combo.isEnabled()
    assert not panel.controls.start_button.isEnabled()
    assert not panel.controls.stop_button.isEnabled()
    assert controller.calls == []


def test_reconnect_requires_a_fresh_state(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    old_panel = attach(
        window, controller, a, state=SequencerState(SequencerMode.CHASE, True, 200, 1)
    )
    controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
    panel = attach(window, controller, a)
    assert panel is not old_panel
    assert not panel.controls.mode_combo.isEnabled()
    assert panel.interval_label.text() == "--"
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, False, 500, 0)
    )
    assert panel.controls.start_button.isEnabled()
    assert panel.controls.speed_combo.currentData() == 500


def test_failed_write_reports_error_without_claiming_state_changed(qapp):
    transport = FakeTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                "fake:a" in window.workspaces
                and window.workspaces["fake:a"].panels["lumaseq"].running_label.text() == "Running"
            )
        )
        panel = window.workspaces["fake:a"].panels["lumaseq"]

        async def reject(channel, payload):
            raise RuntimeError("Command rejected by test board")

        transport.connections["fake:a"].write = reject
        QTest.mouseClick(panel.controls.stop_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: "Command rejected" in window.statusBar().currentMessage())
        assert panel.running_label.text() == "Running"
        assert window.sessions["fake:a"].status == SessionStatus.CONNECTED
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()


def test_change_settings_and_press_start_while_already_running(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(
        window,
        controller,
        a,
        state=SequencerState(SequencerMode.CHASE, True, 200, 1),
    )
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    assert panel.controls.start_button.isEnabled()

    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    assert controller.calls == []
    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    assert controller.calls == [
        (
            "commands",
            a.id,
            "lumaseq",
            (
                bytes([1, 1, 0]),
                bytes([3, 44, 1]),
                bytes([2, 1, 0]),
            ),
        )
    ]
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 300, 2)
    )
    assert panel.running_label.text() == "Running"
    assert panel.mode_label.text() == "Alternating pairs"
    assert panel.interval_label.text() == "300 ms"
    assert panel.controls.start_button.isEnabled()


def test_pending_selections_survive_notifications_and_intermediate_apply_states(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, True, 200, 1))
    window.tabs.setCurrentIndex(1)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 400, 2)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.PAIRS)
    assert panel.controls.speed_combo.currentData() == 300
    assert panel.interval_label.text() == "400 ms"
    assert controller.calls == []

    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 400, 3)
    )
    assert panel.controls.speed_combo.currentData() == 300
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 300, 4)
    )
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 800, 5)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.CHASE)
    assert panel.controls.speed_combo.currentData() == 800
    assert len(controller.calls) == 1


def test_unedited_field_still_follows_board_while_other_field_is_pending(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, True, 200, 1))
    window.tabs.setCurrentIndex(1)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 500, 2)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.PAIRS)
    assert panel.controls.speed_combo.currentData() == 500
    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    assert controller.calls[-1] == (
        "commands",
        a.id,
        "lumaseq",
        (
            bytes([1, 1, 0]),
            bytes([3, 244, 1]),
            bytes([2, 1, 0]),
        ),
    )


def test_stop_does_not_apply_pending_settings(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, True, 200, 1))
    window.tabs.setCurrentIndex(1)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    QTest.mouseClick(panel.controls.stop_button, Qt.MouseButton.LeftButton)
    assert controller.calls == [("command", a.id, "lumaseq", bytes([2, 0, 0]))]
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, False, 200, 2)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.PAIRS)
    assert panel.controls.speed_combo.currentData() == 300


def test_further_edits_after_start_are_preserved_when_its_state_arrives(control_window):
    window, controller = control_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, state=SequencerState(SequencerMode.CHASE, False, 200, 1))
    window.tabs.setCurrentIndex(1)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Up)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, False, 200, 2)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.CHASE)
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 200, 3)
    )
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.CHASE)
    assert panel.controls.speed_combo.currentData() == 300
    assert panel.interval_label.text() == "200 ms"


def test_failed_apply_stops_before_start_and_reports_error(qapp):
    transport = FakeTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                "fake:a" in window.workspaces
                and window.workspaces["fake:a"].panels["lumaseq"].running_label.text() == "Running"
            )
        )
        panel = window.workspaces["fake:a"].panels["lumaseq"]
        window.select_device("fake:a")
        window.tabs.setCurrentIndex(1)
        connection = transport.connections["fake:a"]

        async def reject_interval(channel, payload):
            connection.writes.append((channel, payload))
            if payload[0] == 3:
                raise RuntimeError("Interval rejected by test board")

        connection.write = reject_interval
        QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
        assert connection.writes == []
        QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: "Interval rejected" in window.statusBar().currentMessage())
        assert [payload[0] for channel, payload in connection.writes] == [1, 3]
        assert panel.interval_label.text() == "200 ms"
        assert panel.controls.speed_combo.currentData() == 300
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
