"""Asynchronous GitHub checks and downloads shared by both firmware pages."""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QSettings, QStandardPaths, Signal

from nodelink.firmware.releases import DEFAULT_REPOSITORY, validate_repository
from nodelink.ui.processes import JsonLineReader, configure_python_process


@dataclass
class ReleaseState:
    updated_at: float = 0
    active: bool = False
    action: str = ""
    message: str = "Check GitHub for firmware."
    release: dict | None = None
    releases: list = field(default_factory=list)
    path: str = ""
    progress: int = 0
    log: list = field(default_factory=list)


class ReleaseDownloads(QObject):
    changed = Signal(str)
    downloaded = Signal(str, str)

    def __init__(self, parent=None, *, root=None, settings=None):
        super().__init__(parent)
        self.settings = settings if settings is not None else QSettings("NodeLink", "NodeLink")
        self.root = (
            Path(root)
            if root
            else Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.AppLocalDataLocation
                )
            )
            / "firmware"
        )
        self.states, self.jobs = {}, {}
        self._closing = False

    @property
    def repository(self):
        return self.settings.value("firmware/repository", DEFAULT_REPOSITORY)

    def set_repository(self, repository):
        repository = validate_repository(repository)
        if any(s.active for s in self.states.values()):
            raise ValueError("Wait for firmware downloads to finish.")
        self.settings.setValue("firmware/repository", repository)
        for key, state in self.states.items():
            state.release, state.releases, state.path = None, [], ""
            state.message = "Check GitHub for firmware."
            self.changed.emit(key)

    def state(self, key):
        return self.states.setdefault(key, ReleaseState())

    def check(self, key, installed=None):
        state = self.state(key)
        if state.active or self._closing:
            return False
        state.release, state.releases, state.path = None, [], ""
        self._start(key, "check", {"repository": self.repository, "installed": installed})
        return True

    def select_version(self, key, version):
        state = self.state(key)
        if state.active or self._closing:
            return False
        selected = next((item for item in state.releases if item["version"] == version), None)
        if selected is None:
            raise ValueError("Select a published firmware version.")
        state.release, state.path = selected, ""
        state.updated_at = time.monotonic()
        state.message = selected.get("message", "Firmware selected.")
        self.changed.emit(key)
        return True

    def download(self, key):
        state = self.state(key)
        if state.active or self._closing:
            return False
        if not state.release or not state.release.get("asset"):
            raise ValueError("Check for updates first.")
        state.path = ""
        self._start(
            key, "download", {"release": state.release, "directory": str(self.root / "packages")}
        )
        return True

    def _start(self, key, action, spec):
        self.root.mkdir(parents=True, exist_ok=True)
        manifest = self.root / ("request-" + uuid4().hex + ".json")
        manifest.write_text(json.dumps(spec), encoding="utf-8")
        state = self.state(key)
        state.updated_at = time.monotonic()
        state.active, state.action, state.progress = True, action, 0
        state.message = (
            "Checking for updates..." if action == "check" else "Downloading firmware..."
        )
        state.log.append(state.message)
        process = QProcess(self)
        configure_python_process(process)
        process.setArguments(["-m", "nodelink.firmware.releases", action, str(manifest)])
        job = {
            "process": process,
            "manifest": manifest,
            "events": JsonLineReader(),
            "result": None,
            "path": "",
            "error": "",
        }
        self.jobs[key] = job
        process.readyReadStandardOutput.connect(lambda: self._read(key))
        process.readyReadStandardError.connect(lambda: process.readAllStandardError())
        process.finished.connect(lambda code, status: self._finished(key, code))
        process.errorOccurred.connect(lambda error: self._failed_start(key, error))
        process.start()
        self.changed.emit(key)

    def _read(self, key):
        job = self.jobs.get(key)
        if not job:
            return
        state = self.state(key)
        for event in job["events"].feed(bytes(job["process"].readAllStandardOutput())):
            if "progress" in event:
                state.progress = event["progress"]
            for name in ("result", "path", "error"):
                if name in event:
                    job[name] = event[name]
        self.changed.emit(key)

    def _failed_start(self, key, error):
        if error == QProcess.ProcessError.FailedToStart and key in self.jobs:
            self.jobs[key]["error"] = "Couldn't start the GitHub firmware checker."
            self._finished(key, -1)

    def _finished(self, key, code):
        job = self.jobs.get(key)
        if job is None:
            return
        self._read(key)
        self.jobs.pop(key)
        job["manifest"].unlink(missing_ok=True)
        job["process"].deleteLater()
        state = self.state(key)
        state.active = False
        state.updated_at = time.monotonic()
        if self._closing:
            return
        if code != 0 or job["error"]:
            state.message = job["error"] or "Couldn't complete the firmware request."
        elif job["result"] is not None:
            result = job["result"]
            state.releases = result.get("releases", [])
            state.release = {name: value for name, value in result.items() if name != "releases"}
            state.message = state.release["message"]
        elif job["path"]:
            state.path = job["path"]
            state.message = "Firmware downloaded and verified."
        else:
            state.message = "GitHub returned no firmware result."
        state.log.append(state.message)
        state.log[:] = state.log[-100:]
        self.changed.emit(key)
        if code == 0 and not job["error"] and job["path"]:
            self.downloaded.emit(key, job["path"])

    def cancel(self, key):
        job = self.jobs.get(key)
        if job:
            job["error"] = "Firmware download cancelled."
            job["process"].kill()

    def shutdown(self):
        self._closing = True
        for key, job in tuple(self.jobs.items()):
            job["process"].kill()
            job["process"].waitForFinished(1000)
            if key in self.jobs:
                self._finished(key, -1)
