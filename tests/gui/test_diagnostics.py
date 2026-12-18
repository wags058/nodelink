import csv

import pytest
from PySide6.QtCore import Qt, QThread
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.core.diagnostics import DiagnosticEvent
from nodelink.ui.controller import AppController
from nodelink.ui.theme import apply_theme
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait

pytestmark = pytest.mark.gui


@pytest.fixture
def diagnostic_window(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        yield window, controller
    finally:
        window.close()
        qapp.processEvents()


def connect_fake(window, controller, device):
    controller.session_changed.emit(
        SessionInfo(
            device,
            SessionStatus.CONNECTED,
            frozenset({"lumaseq.state", "lumaseq.commands"}),
            ("lumaseq",),
        )
    )
    return window.workspaces[device.id].panels["diagnostics"]


def open_diagnostics(window, device_id):
    window.select_device(device_id)
    for index in range(window.tabs.count()):
        if window.tabs.tabData(index) == "diagnostics":
            window.tabs.setCurrentIndex(index)
            break


def record(controller, device_id, message, kind="State"):
    controller.diagnostic_event.emit(DiagnosticEvent(device_id, kind, message, "lumaseq"))


def test_history_starts_before_tab_opens_and_stays_with_its_board(diagnostic_window):
    window, controller = diagnostic_window
    a, b = FakeTransport().devices
    record(controller, a.id, "Connecting", "Connection")
    first = connect_fake(window, controller, a)
    second = connect_fake(window, controller, b)
    record(controller, b.id, "B only")
    record(controller, a.id, "A only")
    open_diagnostics(window, a.id)
    assert [event.message for event in first.model.events] == ["Connecting", "A only"]
    open_diagnostics(window, b.id)
    assert [event.message for event in second.model.events] == ["B only"]
    assert controller.calls == []


def test_pause_resume_and_clear_preserve_recording_and_other_board(diagnostic_window, tmp_path):
    window, controller = diagnostic_window
    a, b = FakeTransport().devices
    panel = connect_fake(window, controller, a)
    connect_fake(window, controller, b)
    open_diagnostics(window, a.id)
    record(controller, a.id, "Before pause")
    # Pause includes pending visible updates without waiting for the refresh timer.
    QTest.mouseClick(panel.pause_button, Qt.MouseButton.LeftButton)
    assert [event.message for event in panel.model.events] == ["Before pause"]
    record(controller, a.id, "During pause")
    record(controller, b.id, "Other board")
    assert len(panel.model.events) == 1
    assert len(controller.diagnostics.snapshot(a.id)) == 2
    path = tmp_path / "paused.csv"
    assert panel.export_to(path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["details"] for row in rows] == ["Before pause"]
    QTest.mouseClick(panel.pause_button, Qt.MouseButton.LeftButton)
    assert len(panel.model.events) == 2
    QTest.mouseClick(panel.pause_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(panel.clear_button, Qt.MouseButton.LeftButton)
    assert panel.model.events == ()
    assert not panel.export_button.isEnabled()
    assert controller.diagnostics.snapshot(a.id) == ()
    assert len(controller.diagnostics.snapshot(b.id)) == 1
    record(controller, a.id, "Recorded after clear")
    assert panel.model.events == ()
    QTest.mouseClick(panel.pause_button, Qt.MouseButton.LeftButton)
    assert [event.message for event in panel.model.events] == ["Recorded after clear"]
    assert panel.export_button.isEnabled()
    assert controller.calls == []


def test_live_view_updates_and_reconnect_keeps_history(diagnostic_window):
    window, controller = diagnostic_window
    a = FakeTransport().devices[0]
    panel = connect_fake(window, controller, a)
    open_diagnostics(window, a.id)
    record(controller, a.id, "Before disconnect")
    qt_wait(lambda: panel.model.rowCount() == 1)
    controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
    record(controller, a.id, "Disconnected", "Connection")
    assert [window.tabs.tabData(i) for i in range(window.tabs.count())] == ["diagnostics"]
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Diagnostics"
    assert window.pages.currentWidget() is window.workspaces[a.id]
    qt_wait(lambda: panel.model.rowCount() == 2)
    assert not window.connection_status.property("connected")
    reopened = connect_fake(window, controller, a)
    assert reopened is not panel
    assert [event.message for event in reopened.model.events] == [
        "Before disconnect",
        "Disconnected",
    ]
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Diagnostics"


def test_failure_before_first_connection_is_inspectable(diagnostic_window):
    window, controller = diagnostic_window
    a = FakeTransport().devices[0]
    record(controller, a.id, "Device not found", "Error")
    controller.session_changed.emit(
        SessionInfo(
            a,
            SessionStatus.FAILED,
            error="Device not found",
        )
    )
    open_diagnostics(window, a.id)
    panel = window.workspaces[a.id].panels["diagnostics"]
    assert window.tabs.tabText(0) == "Diagnostics"
    assert panel.model.events[0].message == "Device not found"
    assert window.connection_status.text() == "Failed"


def test_export_dialog_snapshot_cancel_and_write_failure(diagnostic_window, tmp_path, monkeypatch):
    from nodelink.features.diagnostics import QFileDialog

    window, controller = diagnostic_window
    a = FakeTransport().devices[0]
    panel = connect_fake(window, controller, a)
    open_diagnostics(window, a.id)
    record(controller, a.id, 'A, "quoted" error\nsecond line', "Error")
    captured = tmp_path / "captured"

    def choose(*args):
        record(controller, a.id, "Arrived during save dialog")
        return str(captured), "CSV files (*.csv)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    panel.refresh()
    QTest.mouseClick(panel.export_button, Qt.MouseButton.LeftButton)
    with captured.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["device_id"] == a.id
    assert rows[0]["details"] == 'A, "quoted" error\nsecond line'
    previous_feedback = panel.feedback.text()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: ("", ""))
    panel.choose_export()
    assert panel.feedback.text() == previous_feedback
    assert not panel.export_to(tmp_path / "missing" / "capture.csv")
    assert "Could not export" in panel.feedback.text()
    assert len(controller.diagnostics.snapshot(a.id)) == 2
    assert controller.calls == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_diagnostics_render_bounded_history_in_both_themes(qapp, diagnostic_window, theme):
    window, controller = diagnostic_window
    old_theme = qapp.property("nodelinkTheme") or "light"
    try:
        apply_theme(qapp, theme)
        a = FakeTransport().devices[0]
        panel = connect_fake(window, controller, a)
        for index in range(1005):
            record(controller, a.id, str(index))
        open_diagnostics(window, a.id)
        assert panel.model.rowCount() == 1000
        assert panel.model.events[0].message == "5"
        assert not window.grab().isNull()
        assert panel.table.model() is panel.model
    finally:
        apply_theme(qapp, old_theme)


def test_worker_events_reach_gui_store_and_commands_are_not_optimistic(qapp):
    transport = FakeTransport()
    _, profiles, features = load_extensions()
    controller = AppController(
        [TransportDefinition("fake", lambda: transport)],
        profiles,
    )
    window = MainWindow(controller, features)
    window.show()
    received_threads = []
    controller.diagnostics.changed.connect(
        lambda device_id: received_threads.append(QThread.currentThread())
    )
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: any(
                event.kind == "State" for event in controller.diagnostics.snapshot("fake:a")
            )
        )
        open_diagnostics(window, "fake:a")
        panel = window.workspaces["fake:a"].panels["diagnostics"]
        assert panel.model.events[0].message == "Connecting"
        controller.send_command("fake:a", "lumaseq", bytes([2, 0, 0]))
        qt_wait(
            lambda: any(
                event.kind == "Command sent" for event in controller.diagnostics.snapshot("fake:a")
            )
        )
        assert (
            len(
                [
                    event
                    for event in controller.diagnostics.snapshot("fake:a")
                    if event.kind == "State"
                ]
            )
            == 1
        )

        async def reject(channel, payload):
            raise RuntimeError("Simulated write rejection")

        transport.connections["fake:a"].write = reject
        controller.send_command("fake:a", "lumaseq", bytes([2, 1, 0]))
        qt_wait(
            lambda: any(
                "Simulated write rejection" in event.message
                for event in controller.diagnostics.snapshot("fake:a")
            )
        )
        assert not controller.diagnostics.snapshot("fake:b")
        controller.disconnect_device("fake:a")
        qt_wait(lambda: window.sessions["fake:a"].status == SessionStatus.DISCONNECTED)
        qt_wait(lambda: any(event.message == "Disconnected" for event in panel.model.events))
        assert window.tabs.tabText(window.tabs.currentIndex()) == "Diagnostics"
        assert all(thread == qapp.thread() for thread in received_threads)
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
