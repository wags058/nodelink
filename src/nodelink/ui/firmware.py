"""GUI-thread firmware state survives feature-panel recreation on reboot."""
import json
import time
import sys
from dataclasses import dataclass, field
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QSettings, Signal, Slot
from nodelink.core.contracts import SessionStatus
from nodelink.firmware.package import load_package
from nodelink.firmware.wired import locate_nrfutil

@dataclass
class FirmwareState:
    updated_at: float = 0
    connected: bool = False
    identity: object = None
    services: tuple = ()
    active: bool = False
    cancellable: bool = False
    progress: int = 0
    message: str = "Connect a board and read its installed firmware."
    version: str = ""
    images: list = field(default_factory=list)
    log: list = field(default_factory=list)
    package: str = ""

class FirmwareStore(QObject):
    changed = Signal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.states = {}
    def state(self, device):
        return self.states.setdefault(device, FirmwareState())
    def begin(self, device):
        state = self.state(device)
        if state.active:
            return False
        state.active = True
        state.cancellable = True
        state.progress = 0
        state.message = "Starting firmware operation..."
        self.changed.emit(device)
        return True
    @Slot(object)
    def record(self, event):
        state = self.state(event["device_id"])
        for key in ("active", "cancellable", "progress", "images", "version"):
            if key in event:
                setattr(state, key, event[key])
        state.updated_at = time.monotonic()
        state.message = event["message"]
        state.log.append(state.message)
        state.log[:] = state.log[-250:]
        self.changed.emit(event["device_id"])
    @Slot(object)
    def on_session(self, info):
        state = self.state(info.device.id)
        state.connected = info.status == SessionStatus.CONNECTED
        if state.connected:
            state.services = info.services
        self.changed.emit(info.device.id)
    @Slot(str, str, object)
    def on_state(self, device, profile, value):
        if profile == "firmware.info":
            state = self.state(device)
            state.identity = value
            state.version = value.version
            self.changed.emit(device)

class WiredFlasher(QObject):
    changed = Signal()
    finished = Signal()
    def __init__(self, parent=None, guard=lambda: ""):
        super().__init__(parent)
        self.guard = guard
        self.settings = QSettings("NodeLink", "NodeLink")
        self.executable = self.settings.value("firmware/nrfutil", "") or locate_nrfutil()
        self.updated_at = 0
        self.package = ""
        self.probes = []
        self.log = []
        self.message = "Connect the DK's debugger USB port, then scan for probes."
        self.active = False
        self.action = None
        self._success = False
        self._buffer = ""
        self.process = QProcess(self)
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        self.process.setProgram(str(python))
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.readyReadStandardError.connect(self._stderr)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
    def _start(self, action, arguments):
        if self.active:
            raise ValueError("A wired firmware operation is already running.")
        if not self.executable or not Path(self.executable).is_file():
            raise ValueError("Select nrfutil with its device command installed.")
        problem = self.guard() if action == "flash" else ""
        if problem:
            raise ValueError(problem)
        self.settings.setValue("firmware/nrfutil", self.executable)
        self.action, self.active, self._success, self._buffer = action, True, False, ""
        self.message = "Scanning connected debug probes..." if action == "list" else "Programming the selected board. Keep USB connected."
        self.updated_at = time.monotonic()
        self.log.append(self.message)
        self.process.setArguments(["-m", "nodelink.firmware.wired", action, self.executable, *arguments])
        self.process.start()
        self.changed.emit()
    def scan(self):
        self._start("list", [])
    def flash(self, serial, *, acknowledged=False):
        if not acknowledged:
            raise ValueError("Acknowledge replacement of firmware and stored settings before initial flashing.")
        if not serial or serial not in {p["serial"] for p in self.probes}:
            raise ValueError("Scan and select a connected debug probe.")
        load_package(self.package)
        self._start("flash", [serial, self.package])
    @Slot()
    def _read(self):
        self._buffer += bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        lines = self._buffer.split("\n")
        self._buffer = lines.pop()
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if "probes" in event:
                self.probes = event["probes"]
                self.message = f"{len(self.probes)} connected probe(s) found."
            if "message" in event:
                self.message = event["message"]
            if "error" in event:
                self.message = "Failed: " + event["error"]
            if event.get("complete"):
                self._success = True
            self.updated_at = time.monotonic()
            self.log.append(self.message)
        self.log[:] = self.log[-200:]
        self.changed.emit()
    @Slot()
    def _stderr(self):
        value = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        self.log.append(value[-3000:])
    @Slot(int, QProcess.ExitStatus)
    def _finished(self, code, status):
        self._read()
        self.active = False
        if code != 0 or not self._success:
            if not self.message.startswith("Failed:"):
                self.message = "Failed: programming/tool process did not complete."
        self.changed.emit()
        self.finished.emit()
    @Slot(QProcess.ProcessError)
    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.message = "Failed: could not start the firmware tool."
            self._finished(-1, QProcess.ExitStatus.CrashExit)
