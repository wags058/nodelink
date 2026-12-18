"""Run repository pytest suites in a separate, cancellable Python process."""

import codecs
import csv
import importlib.util
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from nodelink.ui.processes import configure_python_process


@dataclass(frozen=True)
class TestResult:
    name: str
    outcome: str
    duration: str
    details: str = ""


def read_results(path):
    results = []
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, details = "Passed", ""
        for tag, label in (("error", "Error"), ("failure", "Failed"), ("skipped", "Skipped")):
            node = case.find(tag)
            if node is not None:
                outcome = label
                details = node.text or node.get("message", "")
                break
        name = ".".join(filter(None, (case.get("classname", ""), case.get("name", ""))))
        results.append(TestResult(name, outcome, case.get("time", "0"), details))
    return results


class ProjectTestRunner(QObject):
    changed = Signal()
    finished = Signal()
    MODES = {"all": "tests", "unit": "tests/unit", "gui": "tests/gui", "hardware": "tests/hardware"}

    def __init__(self, parent=None, *, root=None, hardware_guard=None):
        super().__init__(parent)
        self.root = Path(root) if root else Path(__file__).resolve().parents[3]
        self.hardware_guard = hardware_guard or (lambda address: "")
        self.results = []
        self.output = ""
        self._output_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.status = "Ready"
        self.active = False
        self.cancelled = False
        self.exit_code = None
        self._temporary = None
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.kill_timer = QTimer(self)
        self.kill_timer.setSingleShot(True)
        self.kill_timer.setInterval(2000)
        self.kill_timer.timeout.connect(self.process.kill)

    def readiness(self, mode, address="", include_hardware=False):
        if mode not in self.MODES:
            return "Select a test suite."
        if not (self.root / "pyproject.toml").is_file() or not (self.root / "tests").is_dir():
            return "Project tests were not found. Run NodeLink from its source checkout."
        if importlib.util.find_spec("pytest") is None:
            return "pytest is missing. Run 'uv sync --group dev' in the NodeLink repository, then restart."
        hardware = mode == "hardware" or (mode == "all" and include_hardware)
        if hardware:
            if not address.strip():
                return "Enter the exact Bluetooth address of the board to test."
            return self.hardware_guard(address.strip())
        return ""

    def start(self, mode, address="", include_hardware=False):
        if self.active:
            return False
        reason = self.readiness(mode, address, include_hardware)
        if reason:
            self.status = reason
            self.changed.emit()
            return False
        self._temporary = tempfile.TemporaryDirectory(prefix="nodelink-pytest-")
        self._report = Path(self._temporary.name) / "results.xml"
        self._cancel_file = Path(self._temporary.name) / "cancel"
        self._hardware = mode == "hardware" or (mode == "all" and include_hardware)
        self.results = []
        self.output = ""
        self._output_decoder.reset()
        self.cancelled = False
        self.exit_code = None
        self.active = True
        self.status = "Running " + mode + " tests..."
        args = [
            "-m",
            "nodelink.pytest_worker",
            str(self._cancel_file),
            self.MODES[mode],
            "-v",
            "--tb=short",
            "--color=no",
            "--capture=tee-sys",
            "--junitxml=" + str(self._report),
        ]
        if mode == "hardware" or (mode == "all" and include_hardware):
            args.extend(["--run-hardware", "--device", address.strip()])
        configure_python_process(
            self.process,
            environment={"QT_QPA_PLATFORM": "offscreen"},
            remove_environment=("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST"),
        )
        self.process.setWorkingDirectory(str(self.root))
        self.process.setArguments(args)
        self.changed.emit()
        self.process.start()
        return True

    def _read_output(self):
        text = self._output_decoder.decode(bytes(self.process.readAllStandardOutput()))
        self.output = (self.output + text)[-300000:]
        self.changed.emit()

    def cancel(self):
        if self.active and not self.cancelled:
            self.cancelled = True
            self.status = (
                "Cancelling tests; allowing board cleanup to finish..."
                if self._hardware
                else "Cancelling tests..."
            )
            self.changed.emit()
            self._cancel_file.touch()
            self.kill_timer.start(30000 if self._hardware else 3000)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart and self.active:
            self.status = "Could not start pytest: " + self.process.errorString()
            self._complete()

    def _finished(self, exit_code, exit_status):
        if not self.active:
            return
        self._read_output()
        self.output = (self.output + self._output_decoder.decode(b"", final=True))[-300000:]
        self.exit_code = exit_code
        report_error = ""
        if self._report.is_file():
            try:
                self.results = read_results(self._report)
            except (OSError, ET.ParseError) as exc:
                report_error = " Could not read results: " + str(exc)
        counts = {
            key: sum(item.outcome == key for item in self.results)
            for key in ("Passed", "Failed", "Error", "Skipped")
        }
        summary = (
            f"{counts['Passed']} passed, {counts['Failed']} failed, "
            f"{counts['Error']} errors, {counts['Skipped']} skipped"
        )
        if self.cancelled:
            self.status = "Cancelled. " + (
                summary if self.results else "See output for partial progress."
            )
        elif exit_status == QProcess.ExitStatus.CrashExit:
            self.status = "Test process stopped unexpectedly. See output for details."
        elif exit_code == 0 and self.results and not report_error:
            self.status = "Completed: " + summary
        else:
            self.status = f"pytest exited with code {exit_code}: {summary}. See output for details."
        self.status += report_error
        self._complete()

    def _complete(self):
        self.kill_timer.stop()
        self.active = False
        if self._temporary:
            self._temporary.cleanup()
            self._temporary = None
        self.changed.emit()
        self.finished.emit()

    def export_csv(self, path):
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                ("test", "result", "duration_seconds", "details", "run_status", "exit_code")
            )
            for item in self.results:
                writer.writerow(
                    (
                        item.name,
                        item.outcome,
                        item.duration,
                        item.details,
                        self.status,
                        self.exit_code,
                    )
                )
