import asyncio
import csv
from datetime import datetime, timezone

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.protocols.lumaseq_timing import LedTiming
from nodelink.ui.controller import AppController
from nodelink.ui.theme import apply_theme
from nodelink.ui.window import MainWindow
from nodelink.verification.results import (
    CheckResult, SuiteOptions, SuiteReport, SuiteUpdate, Verdict,
)
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait
from tests.suite_fakes import SuiteTransport

pytestmark = pytest.mark.gui


@pytest.fixture
def suite_window(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        yield window, controller
    finally:
        window.close()
        qapp.processEvents()


def attach(window, controller, device, timing=True):
    caps = {"lumaseq.state", "lumaseq.commands"}
    if timing:
        caps.add("lumaseq.timing")
    controller.session_changed.emit(SessionInfo(
        device, SessionStatus.CONNECTED, frozenset(caps), ("lumaseq",),
    ))
    controller.state_changed.emit(
        device.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 200, 1),
    )
    if timing:
        controller.state_changed.emit(
            device.id, "lumaseq.timing", LedTiming(1, True, 1, 1000),
        )
    return window.workspaces[device.id].panels["automated_tests"]


def open_suite(window, device_id):
    window.select_device(device_id)
    for index in range(window.tabs.count()):
        if window.tabs.tabData(index) == "automated_tests":
            window.tabs.setCurrentIndex(index)
            return
    raise AssertionError("Automated tests tab missing")


def complete(controller, device, run_id="complete"):
    now = datetime.now(timezone.utc)
    report = SuiteReport(
        run_id, device, now, now, SuiteOptions(),
        (CheckResult("Chase / 100 ms", Verdict.PASS, "Timing verified.", 8, 0, 100, 100, 100, 100, 0),
         CheckResult("Restore original settings", Verdict.PASS, "Settings confirmed.")),
        SequencerState(SequencerMode.CHASE, True, 200, 1),
    )
    controller.verifications.record(SuiteUpdate(
        device.id, run_id, "Completed", "Suite result: Pass", report.results, report,
    ))
    return report


def test_run_and_cancel_target_selected_board_and_lock_only_its_controls(suite_window):
    window, controller = suite_window
    a, b = FakeTransport().devices
    a_panel = attach(window, controller, a)
    b_panel = attach(window, controller, b)
    open_suite(window, a.id)
    a_panel.tolerance.setValue(12.5)
    QTest.mouseClick(a_panel.run_button, Qt.MouseButton.LeftButton)
    assert controller.calls[0][0:2] == ("verify", a.id)
    assert controller.calls[0][2].tolerance_ms == 12.5
    assert not a_panel.run_button.isEnabled()
    assert not a_panel.tolerance.isEnabled()
    a_controls = window.workspaces[a.id].panels["lumaseq"].controls
    b_controls = window.workspaces[b.id].panels["lumaseq"].controls
    assert not a_controls.start_button.isEnabled()
    assert b_controls.start_button.isEnabled()
    a_controls._start()
    assert len(controller.calls) == 1
    QTest.mouseClick(a_panel.cancel_button, Qt.MouseButton.LeftButton)
    assert controller.calls[-1] == ("cancel_verify", a.id)
    update = controller.verifications.latest(a.id)
    controller.verifications.record(SuiteUpdate(a.id, update.run_id, "Restoring", "Restoring"))
    assert not a_panel.cancel_button.isEnabled()
    assert not a_controls.start_button.isEnabled()
    complete(controller, a, update.run_id)
    assert a_controls.start_button.isEnabled()
    assert a_panel.run_button.isEnabled()
    assert a_panel.export_button.isEnabled()
    assert b_panel.table.rowCount() == 0


def test_results_survive_disconnect_and_workspace_recreation(suite_window, tmp_path):
    window, controller = suite_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a)
    report = complete(controller, a)
    open_suite(window, a.id)
    controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Automated tests"
    assert not panel.run_button.isEnabled()
    assert panel.export_button.isEnabled()
    assert panel.export_to(tmp_path / "offline.csv")
    reopened = attach(window, controller, a)
    assert reopened is not panel
    assert reopened.table.rowCount() == 2
    assert reopened.table.item(0, 1).text() == "Pass"
    assert controller.verifications.latest(a.id).report == report


def test_legacy_firmware_explains_requirement_without_disabling_manual_controls(suite_window):
    window, controller = suite_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a, timing=False)
    assert not panel.run_button.isEnabled()
    assert "LED timing" in panel.readiness.text()
    assert window.workspaces[a.id].panels["lumaseq"].controls.start_button.isEnabled()
    assert controller.calls == []


def test_export_snapshot_cancel_and_write_errors(suite_window, tmp_path, monkeypatch):
    from nodelink.features.automated_tests import QFileDialog
    window, controller = suite_window
    a = FakeTransport().devices[0]
    panel = attach(window, controller, a)
    complete(controller, a)
    path = tmp_path / "report"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    QTest.mouseClick(panel.export_button, Qt.MouseButton.LeftButton)
    with path.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    assert rows[0]["device_id"] == a.id
    assert rows[0]["overall"] == "Pass"
    feedback = panel.feedback.text()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: ("", ""))
    panel.choose_export()
    assert panel.feedback.text() == feedback
    assert not panel.export_to(tmp_path / "missing" / "bad.csv")
    assert "Could not export" in panel.feedback.text()
    assert panel.table.rowCount() == 2


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_completed_results_render_in_both_themes_and_compact_window(qapp, suite_window, theme):
    window, controller = suite_window
    old_theme = qapp.property("nodelinkTheme") or "light"
    try:
        a = FakeTransport().devices[0]
        panel = attach(window, controller, a)
        complete(controller, a)
        open_suite(window, a.id)
        apply_theme(qapp, theme)
        window.resize(860, 560)
        qapp.processEvents()
        assert not window.grab().isNull()
        assert panel.table.horizontalScrollBar().maximum() == 0
    finally:
        apply_theme(qapp, old_theme)


def test_actual_worker_completes_default_suite_and_keeps_background_navigation(qapp):
    transport = SuiteTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    gate = asyncio.Event()
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        controller.connect_device("fake:b")
        qt_wait(lambda: all(
            device_id in window.workspaces and
            window.workspaces[device_id].panels["automated_tests"].run_button.isEnabled()
            for device_id in ("fake:a", "fake:b")
        ))
        transport.connections["fake:a"].gate = gate
        open_suite(window, "fake:a")
        panel = window.workspaces["fake:a"].panels["automated_tests"]
        QTest.mouseClick(panel.run_button, Qt.MouseButton.LeftButton)
        qt_wait(lambda: transport.connections["fake:a"].interval == 100
                and transport.connections["fake:a"].running)
        assert not window.workspaces["fake:a"].panels["lumaseq"].controls.start_button.isEnabled()
        assert window.workspaces["fake:b"].panels["lumaseq"].controls.start_button.isEnabled()
        window.show_settings()
        controller._loop.call_soon_threadsafe(gate.set)
        qt_wait(lambda: controller.verifications.latest("fake:a").report is not None)
        report = controller.verifications.latest("fake:a").report
        assert report.verdict == "Pass"
        assert len(report.results) == 8
        assert window.pages.currentWidget() is window.settings_page
        assert panel.table.rowCount() == 8
        connection = transport.connections["fake:a"]
        assert (connection.mode, connection.running, connection.interval) == connection.original
        assert transport.connections["fake:b"].writes == []
        assert not controller.verifications.active("fake:a")
    finally:
        controller._loop.call_soon_threadsafe(gate.set)
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()


def test_window_close_restores_active_suite_before_disconnecting(qapp):
    transport = SuiteTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    gate = asyncio.Event()
    controller.scan()
    qt_wait(lambda: window.connections.device_combo.count() == 2)
    controller.connect_device("fake:a")
    qt_wait(lambda: "fake:a" in window.workspaces
            and window.workspaces["fake:a"].panels["automated_tests"].run_button.isEnabled())
    connection = transport.connections["fake:a"]
    connection.gate = gate
    try:
        controller.start_verification("fake:a", SuiteOptions(intervals=(100,), operation_timeout=0.2))
        qt_wait(lambda: connection.interval == 100 and connection.running)
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
        assert connection.closed
        assert (connection.mode, connection.running, connection.interval) == connection.original
        report = controller.verifications.latest("fake:a").report
        assert report is not None and report.cancelled
        assert report.results[-1].verdict == Verdict.PASS
    finally:
        if not controller.is_stopped:
            controller._loop.call_soon_threadsafe(gate.set)
            window.close()
            qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
