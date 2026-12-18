import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.ui.project_test_runner import TestResult as ProjectResult
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController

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
    controller.session_changed.emit(
        SessionInfo(
            device,
            SessionStatus.CONNECTED,
            frozenset(caps),
            ("lumaseq",),
        )
    )
    return window.project_tests_page


@pytest.mark.parametrize("timing", [False, True])
def test_pytest_run_is_available_without_timing_feedback_or_connection(suite_window, timing):
    window, controller = suite_window
    device = FakeTransport().devices[0]
    panel = attach(window, controller, device, timing)
    window.show_project_tests()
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
    window.show_project_tests()
    assert panel.table.rowCount() == 1
    window.show_project_tests()
    assert window.project_tests_page.table.rowCount() == 1
    controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
    reopened = attach(window, controller, device)
    assert reopened is panel
    assert reopened.table.item(0, 1).text() == "Passed"
    assert reopened.export_button.isEnabled()
    assert reopened.run_button.isEnabled()
