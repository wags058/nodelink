"""Simple J-Link provisioning with advanced tools kept out of the main flow."""
from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)
from nodelink.firmware.package import load_package
from nodelink.ui.firmware_details import FirmwareDetails, display_version

class FirmwareToolsPage(QWidget):
    KEY = "jlink"
    def __init__(self, runner, releases, parent=None):
        super().__init__(parent)
        self.runner, self.releases = runner, releases
        self.pending_serial = None
        self.local_version = ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 24, 30, 24)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        body = QWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        card = QFrame(body)
        card.setObjectName("card")
        card.setMaximumWidth(720)
        content = QVBoxLayout(card)
        content.setContentsMargins(26, 24, 26, 24)
        content.setSpacing(16)
        intro = QLabel("Connect your board's J-Link USB port.", card)
        intro.setWordWrap(True)
        self.probes = QComboBox(card)
        self.probes.setPlaceholderText("Select a board")
        self.scan = QPushButton("Find board", card)
        self.scan.clicked.connect(self._scan)
        probe_row = QHBoxLayout()
        probe_row.addWidget(self.probes, 1)
        probe_row.addWidget(self.scan)
        self.package = QLabel("Firmware  --", card)
        self.check = QPushButton("Check for updates", card)
        self.check.clicked.connect(self._check)
        self.ack = QCheckBox("Erase board settings", card)
        self.ack.setToolTip("J-Link flashing replaces firmware and clears stored board settings.")
        self.ack.toggled.connect(self.refresh)
        self.program = QPushButton("Flash firmware", card)
        self.program.setObjectName("primaryButton")
        self.program.clicked.connect(self._flash)
        actions = QHBoxLayout()
        actions.addWidget(self.check)
        actions.addWidget(self.program)
        self.status = QLabel(card)
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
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
        content.addLayout(actions)
        for item in (self.ack, self.status, self.advanced_toggle, self.advanced, self.details):
            content.addWidget(item)
        centered = QHBoxLayout()
        centered.addStretch()
        centered.addWidget(card, 1)
        centered.addStretch()
        layout.addLayout(centered)
        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)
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
        if [self.probes.itemData(i) for i in range(self.probes.count())] != [p["serial"] for p in runner.probes]:
            self.probes.blockSignals(True)
            self.probes.clear()
            for probe in runner.probes:
                name = "nRF54LM20 DK" if probe["board"] == "PCA10184" else probe["board"]
                self.probes.addItem(f"{name}  |  {probe['serial']}", probe["serial"])
            index = self.probes.findData(selected)
            self.probes.setCurrentIndex(index if index >= 0 else (0 if self.probes.count() == 1 else -1))
            self.probes.blockSignals(False)
        busy = runner.active or remote.active
        release = remote.release or {}
        ready = bool((runner.package and self.local_version) or release.get("asset"))
        self.program.setEnabled(not busy and ready and bool(self.probes.currentData()) and self.ack.isChecked())
        for item in (self.scan, self.check, self.choose, self.browse, self.ack, self.probes):
            item.setEnabled(not busy)
        self.tool.setText(runner.executable)
        if self.local_version and runner.package:
            self.package.setText("Local firmware  " + display_version(self.local_version))
        elif release.get("version"):
            self.package.setText("Firmware  " + display_version(release["version"]))
        else:
            self.package.setText("Firmware  --")
        self.status.setText(runner.message if runner.active or runner.updated_at > remote.updated_at else remote.message)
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
            self._act(lambda: self.runner.flash(self.probes.currentData(), acknowledged=self.ack.isChecked()))
        else:
            self.pending_serial = self.probes.currentData()
            self._act(lambda: self.releases.download(self.KEY))

    @Slot(str, str)
    def _downloaded(self, key, path):
        if key != self.KEY or self.pending_serial is None:
            return
        serial, self.pending_serial = self.pending_serial, None
        if self.probes.currentData() != serial or not self.ack.isChecked():
            self.status.setText("Board selection changed. Select Flash firmware again.")
            return
        self.runner.package = path
        self._act(lambda: self.runner.flash(serial, acknowledged=True))

    def _tool(self):
        path, _ = QFileDialog.getOpenFileName(self, "Locate Nordic nrfutil", "", "Executable (*.exe);;All files (*)")
        if path:
            self.runner.executable = path
            self.refresh()

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose local firmware", "", "NodeLink firmware (*.nlfw)")
        if path:
            def select():
                package = load_package(path)
                self.runner.package = str(package.path)
                self.local_version = package.info.version
                self.refresh()
            self._act(select)
