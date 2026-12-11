import asyncio

import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.ui.controller import AppController
from nodelink.ui.project_test_runner import TestResult as ProjectResult
from nodelink.ui.window import MainWindow
from nodelink.verification.results import SuiteOptions, Verdict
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


def attach(window, controller, device, timing=False):
    caps = {"lumaseq.state", "lumaseq.commands"}
    if timing:
        caps.add("lumaseq.timing")
    controller.session_changed.emit(SessionInfo(
        device, SessionStatus.CONNECTED, frozenset(caps), ("lumaseq",),
    ))
    return window.workspaces[device.id].panels["automated_tests"].project_panel


def open_suite(window, device_id):
    window.select_device(device_id)
    for index in range(window.tabs.count()):
        if window.tabs.tabData(index) == "automated_tests":
            window.tabs.setCurrentIndex(index)
            return
    raise AssertionError("Automated tests tab missing")


@pytest.mark.parametrize("timing", [False, True])
def test_pytest_run_is_available_without_timing_feedback_or_connection(suite_window, timing):
    window, controller = suite_window
    device = FakeTransport().devices[0]
    panel = attach(window, controller, device, timing)
    open_suite(window, device.id)
    assert panel.isVisible()
    assert panel.runner == window.project_tests
    assert panel.mode_combo.currentData() == "all"
    assert panel.run_button.isEnabled()
    controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
    assert panel.run_button.isEnabled()
    assert controller.calls == []


def test_pytest_results_are_shared_with_sidebar_and_survive_workspace_recreation(suite_window):
    window, controller = suite_window
    device = FakeTransport().devices[0]
    panel = attach(window, controller, device)
    runner = window.project_tests
    runner.results = [ProjectResult("example.test_pass", "Passed", "0.01")]
    runner.status = "Completed: 1 passed"
    runner.changed.emit()
    open_suite(window, device.id)
    assert panel.table.rowCount() == 1
    window.show_project_tests()
    assert window.project_tests_page.table.rowCount() == 1
    controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
    reopened = attach(window, controller, device)
    assert reopened is not panel
    assert reopened.table.item(0, 1).text() == "Passed"
    assert reopened.export_button.isEnabled()
    assert reopened.run_button.isEnabled()


def test_actual_worker_completes_default_suite_and_keeps_background_navigation(qapp):
    transport = SuiteTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    gate = asyncio.Event()
    received = set()
    controller.state_changed.connect(lambda device, profile, state: received.add((device, profile)))
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        controller.connect_device("fake:b")
        qt_wait(lambda: all(
            (device_id, "lumaseq") in received and (device_id, "lumaseq.timing") in received
            for device_id in ("fake:a", "fake:b")
        ))
        transport.connections["fake:a"].gate = gate
        open_suite(window, "fake:a")
        controller.start_verification("fake:a", SuiteOptions())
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
    received = set()
    controller.state_changed.connect(lambda device, profile, state: received.add((device, profile)))
    controller.scan()
    qt_wait(lambda: window.connections.device_combo.count() == 2)
    controller.connect_device("fake:a")
    qt_wait(lambda: ("fake:a", "lumaseq") in received
            and ("fake:a", "lumaseq.timing") in received)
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
