"""Simple J-Link provisioning with advanced tools kept out of the main flow."""

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nodelink.firmware.package import load_package
from nodelink.ui.firmware_widgets import (
    FirmwareDetails,
    FirmwareVersionPicker,
    display_version,
    firmware_card,
)
from nodelink.ui.widgets import wrapped_label


class FirmwareToolsPage(QWidget):
    KEY = "jlink"

    def __init__(self, runner, releases, parent=None):
        super().__init__(parent)
        self.runner, self.releases = runner, releases
        self.pending_serial = None
        self.pending_version = None
        self.local_version = ""
        card, content = firmware_card(self, spacing=16)
        intro = wrapped_label("Connect your board's J-Link USB port.", card)
        self.probes = QComboBox(card)
        self.probes.setPlaceholderText("Select a board")
        self.scan = QPushButton("Find board", card)
        self.scan.clicked.connect(self._scan)
        probe_row = QHBoxLayout()
        probe_row.addWidget(self.probes, 1)
        probe_row.addWidget(self.scan)
        self.package = QLabel("Firmware version", card)
        self.versions = FirmwareVersionPicker(releases, self.KEY, card)
        self.check = QPushButton("Check for updates", card)
        self.check.clicked.connect(self._check)
        reset_note = wrapped_label("Flashing resets saved board settings.", card, role="muted")
        self.program = QPushButton("Flash firmware", card)
        self.program.setObjectName("primaryButton")
        self.program.clicked.connect(self._flash)
        actions = QHBoxLayout()
        actions.addWidget(self.check)
        actions.addWidget(self.program)
        self.status = wrapped_label("", card, role="muted")
        self.advanced_toggle = QToolButton(card)
        self.advanced_toggle.setText("Advanced")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setAutoRaise(True)
        self.advanced = QWidget(card)
        self.advanced.hide()
        advanced = QVBoxLayout(self.advanced)
        advanced.setContentsMargins(0, 0, 0, 0)
        self.tool = QLineEdit(runner.executable, self.advanced)
        self.tool.setReadOnly(True)
        self.browse = QPushButton("Locate Nordic tool", self.advanced)
        self.browse.clicked.connect(self._tool)
        tool_row = QHBoxLayout()
        tool_row.addWidget(self.tool, 1)
        tool_row.addWidget(self.browse)
        advanced.addLayout(tool_row)
        self.choose = QPushButton("Use local firmware", self.advanced)
        self.choose.clicked.connect(self._choose)
        advanced.addWidget(self.choose)
        self.advanced_toggle.toggled.connect(self.advanced.setVisible)
        self.details = FirmwareDetails(card)
        content.addWidget(intro)
        content.addLayout(probe_row)
        content.addWidget(self.package)
        content.addWidget(self.versions)
        content.addLayout(actions)
        for item in (reset_note, self.status, self.advanced_toggle, self.advanced, self.details):
            content.addWidget(item)
        runner.changed.connect(self.refresh)
        releases.changed.connect(self._release_changed)
        releases.downloaded.connect(self._downloaded)
        self.probes.currentIndexChanged.connect(self.refresh)
        self.refresh()

    @Slot(str)
    def _release_changed(self, key):
        if key == self.KEY:
            self.refresh()

    @Slot()
    def refresh(self, *args):
        runner = self.runner
        remote = self.releases.state(self.KEY)
        selected = self.probes.currentData()
        if [self.probes.itemData(i) for i in range(self.probes.count())] != [
            p["serial"] for p in runner.probes
        ]:
            self.probes.blockSignals(True)
            self.probes.clear()
            for probe in runner.probes:
                name = "nRF54LM20 DK" if probe["board"] == "PCA10184" else probe["board"]
                self.probes.addItem(f"{name}  |  {probe['serial']}", probe["serial"])
            index = self.probes.findData(selected)
            self.probes.setCurrentIndex(
                index if index >= 0 else (0 if self.probes.count() == 1 else -1)
            )
            self.probes.blockSignals(False)
        busy = runner.active or remote.active
        release = remote.release or {}
        ready = bool((runner.package and self.local_version) or release.get("asset"))
        problem = runner.guard()
        self.program.setEnabled(
            not busy and ready and bool(self.probes.currentData()) and not problem
        )
        self.program.setToolTip(problem)
        for item in (self.scan, self.check, self.choose, self.browse, self.probes):
            item.setEnabled(not busy)
        self.versions.refresh(enabled=not busy and not bool(self.local_version))
        self.versions.setVisible(not bool(self.local_version))
        self.tool.setText(runner.executable)
        if self.local_version and runner.package:
            self.package.setText("Local firmware  " + display_version(self.local_version))
        else:
            self.package.setText("Firmware version")
        message = (
            runner.message
            if runner.active or runner.updated_at > remote.updated_at
            else remote.message
        )
        self.status.setText(problem if problem and ready and not busy else message)
        self.details.set_lines(remote.log + runner.log)

    def _act(self, callback):
        try:
            callback()
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def _scan(self):
        self._act(self.runner.scan)

    def _check(self):
        self.runner.package, self.local_version = "", ""
        self._act(lambda: self.releases.check(self.KEY))

    def _flash(self):
        if self.runner.package and self.local_version:
            self._act(lambda: self.runner.flash(self.probes.currentData()))
        else:
            self.pending_serial = self.probes.currentData()
            self.pending_version = (self.releases.state(self.KEY).release or {}).get("version")
            self._act(lambda: self.releases.download(self.KEY))

    @Slot(str, str)
    def _downloaded(self, key, path):
        if key != self.KEY or self.pending_serial is None:
            return
        serial, self.pending_serial = self.pending_serial, None
        release = self.releases.state(self.KEY).release or {}
        if self.probes.currentData() != serial or release.get("version") != self.pending_version:
            self.status.setText("Board or firmware selection changed. Select Flash firmware again.")
            return
        self.runner.package = path
        self._act(lambda: self.runner.flash(serial))

    def _tool(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Locate Nordic nrfutil", "", "Executable (*.exe);;All files (*)"
        )
        if path:
            self.runner.executable = path
            self.refresh()

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose local firmware", "", "NodeLink firmware (*.nlfw)"
        )
        if path:

            def select():
                package = load_package(path)
                self.runner.package = str(package.path)
                self.local_version = package.info.version
                self.refresh()

            self._act(select)
