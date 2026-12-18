import csv

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.ui.project_test_runner import ProjectTestRunner, read_results
from nodelink.ui.project_tests import ProjectTestsPanel
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait

pytestmark = pytest.mark.gui


@pytest.fixture
def project(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    for folder in ("unit", "gui", "hardware"):
        (tmp_path / "tests" / folder).mkdir(parents=True)
    (tmp_path / "tests/unit/test_sample.py").write_text(
        "import pytest\n"
        "def test_pass():\n    assert 2 + 2 == 4\n"
        "def test_fail():\n    assert 1 == 2\n"
        "@pytest.mark.skip(reason='example skip')\n"
        "def test_skip():\n    pass\n",
        encoding="utf-8",
    )
    return tmp_path


def test_actual_process_reports_pass_failure_skip_and_exports(qapp, project, tmp_path):
    runner = ProjectTestRunner(root=project)
    panel = ProjectTestsPanel(runner)
    panel.mode_combo.setCurrentIndex(panel.mode_combo.findData("unit"))
    panel.show()
    try:
        assert panel.run_button.isEnabled()
        QTest.mouseClick(panel.run_button, Qt.MouseButton.LeftButton)
        assert runner.active
        assert not panel.run_button.isEnabled()
        assert panel.cancel_button.isEnabled()
        assert not runner.start("unit")
        qt_wait(lambda: not runner.active, timeout=20)
        assert runner.exit_code == 1
        assert [r.outcome for r in runner.results] == ["Passed", "Failed", "Skipped"]
        assert panel.table.rowCount() == 3
        assert "1 passed, 1 failed" in panel.progress.text()
        assert "assert 1 == 2" in runner.results[1].details
        assert "test_pass PASSED" in panel.output.toPlainText()
        assert panel.export_button.isEnabled()
        path = tmp_path / "results.csv"
        assert panel.export_to(path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert rows[1]["result"] == "Failed"
        assert not panel.export_to(tmp_path / "missing" / "results.csv")
    finally:
        runner.cancel()
        qt_wait(lambda: not runner.active, timeout=10)
        panel.close()


def test_cancel_process_allows_another_run(qapp, project):
    source = project / "tests/unit/test_sample.py"
    source.write_text(
        "import time\n"
        "from pathlib import Path\n"
        "def test_slow():\n"
        "    print('STARTED', flush=True)\n"
        "    try:\n"
        "        while True:\n            time.sleep(0.05)\n"
        "    finally:\n        Path('cleanup.txt').write_text('done')\n",
        encoding="utf-8",
    )
    runner = ProjectTestRunner(root=project)
    try:
        assert runner.start("unit")
        qt_wait(lambda: "STARTED" in runner.output, timeout=20)
        runner.cancel()
        qt_wait(lambda: not runner.active, timeout=10)
        assert runner.cancelled
        assert runner.status.startswith("Cancelled")
        assert (project / "cleanup.txt").read_text() == "done"
        source.write_text("def test_next():\n    assert True\n", encoding="utf-8")
        assert runner.start("unit")
        qt_wait(lambda: not runner.active, timeout=20)
        assert runner.exit_code == 0
        assert runner.results[0].outcome == "Passed"
    finally:
        runner.cancel()
        qt_wait(lambda: not runner.active, timeout=10)


def test_collection_errors_are_visible(qapp, project):
    (project / "tests/unit/test_sample.py").write_text("this is invalid python !", encoding="utf-8")
    runner = ProjectTestRunner(root=project)
    assert runner.start("unit")
    qt_wait(lambda: not runner.active, timeout=20)
    assert runner.exit_code == 2
    assert "SyntaxError" in runner.output
    assert "exited with code 2" in runner.status
    assert runner.results[0].outcome == "Error"


def test_suite_arguments_and_hardware_opt_in(qapp, project):
    runner = ProjectTestRunner(root=project)
    assert runner.readiness("hardware")
    assert not runner.start("hardware")
    runner.process.start = lambda: None
    assert runner.start("all")
    args = runner.process.arguments()
    assert "tests" in args
    assert "--run-hardware" not in args
    runner._complete()
    assert runner.start("hardware", "AA:BB:CC:DD:EE:FF")
    args = runner.process.arguments()
    assert "tests/hardware" in args
    assert args[-3:] == ["--run-hardware", "--device", "AA:BB:CC:DD:EE:FF"]
    runner._complete()
    assert runner.start("all", "AA:BB", True)
    assert "--run-hardware" in runner.process.arguments()
    runner._complete()


def test_global_access_without_a_board_and_hardware_connection_guard(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        QTest.mouseClick(window.sidebar.tests_button, Qt.MouseButton.LeftButton)
        panel = window.project_tests_page
        assert window.pages.currentWidget() is panel
        assert panel.run_button.isEnabled()
        assert not controller.calls
        device = FakeTransport().devices[0]
        controller.session_changed.emit(
            SessionInfo(
                device,
                SessionStatus.CONNECTED,
                frozenset({"lumaseq.state", "lumaseq.commands"}),
                ("lumaseq",),
            )
        )
        assert window.pages.currentWidget() is panel
        panel.mode_combo.setCurrentIndex(panel.mode_combo.findData("hardware"))
        panel.address.setText(device.address)
        assert not panel.run_button.isEnabled()
        assert "Disconnect" in panel.readiness.text()
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert panel.run_button.isEnabled()
        panel.mode_combo.setCurrentIndex(panel.mode_combo.findData("gui"))
        assert panel.run_button.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_missing_project_and_pytest_have_actionable_messages(qapp, project, monkeypatch):
    runner = ProjectTestRunner(root=project / "missing")
    assert "source checkout" in runner.readiness("unit")
    runner.root = project
    monkeypatch.setattr("nodelink.ui.project_test_runner.importlib.util.find_spec", lambda _: None)
    assert "uv sync" in runner.readiness("gui")


def test_xml_reader_keeps_test_details(tmp_path):
    path = tmp_path / "results.xml"
    path.write_text(
        '<testsuites><testsuite><testcase classname="suite" name="test_name" time="0.25">'
        '<failure message="bad">expected value</failure></testcase></testsuite></testsuites>',
        encoding="utf-8",
    )
    result = read_results(path)[0]
    assert (result.name, result.outcome, result.duration, result.details) == (
        "suite.test_name",
        "Failed",
        "0.25",
        "expected value",
    )


def test_window_close_cancels_child_process_before_finishing(qapp, project):
    source = project / "tests/unit/test_sample.py"
    source.write_text(
        "import time\n"
        "def test_slow():\n"
        "    print('STARTED', flush=True)\n"
        "    while True:\n        time.sleep(0.05)\n",
        encoding="utf-8",
    )
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.project_tests.root = project
    window.show()
    assert window.project_tests.start("unit")
    qt_wait(lambda: "STARTED" in window.project_tests.output, timeout=20)
    window.close()
    qt_wait(lambda: not window.project_tests.active and not window.isVisible(), timeout=10)
    assert controller.is_stopped
    assert window.project_tests.cancelled


def test_worker_preserves_utf8_output_split_across_reads_and_reruns(qapp, project):
    source = project / "tests/unit/test_sample.py"
    source.write_text(
        "import os, time\n"
        "def test_unicode_output():\n"
        "    for value in 'caf\\u00e9 \\u2713'.encode('utf-8'):\n"
        "        os.write(1, bytes([value]))\n"
        "        time.sleep(.08)\n"
        "    os.write(1, b'\\n')\n",
        encoding="utf-8",
    )
    runner = ProjectTestRunner(root=project)
    try:
        for _ in range(2):
            assert runner.start("unit")
            qt_wait(lambda: not runner.active, timeout=20)
            assert runner.exit_code == 0
            assert "café ✓" in runner.output
            assert "\ufffd" not in runner.output
    finally:
        runner.cancel()
        qt_wait(lambda: not runner.active, timeout=10)
