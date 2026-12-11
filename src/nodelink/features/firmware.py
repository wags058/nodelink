"""Two-action GitHub firmware updates with an optional detail log."""
from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)
from nodelink.firmware.package import SMP_SERVICE, version_tuple
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.firmware_details import FirmwareDetails, display_version

class FirmwarePanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.store = context.controller.firmware
        self.releases = context.controller.releases
        self.pending_update = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 24, 30, 24)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        body = QWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame(body)
        self.card.setObjectName("card")
        self.card.setMaximumWidth(720)
        card = QVBoxLayout(self.card)
        card.setContentsMargins(26, 24, 26, 24)
        card.setSpacing(18)
        title = QLabel("Firmware updates", self.card)
        title.setObjectName("cardTitle")
        self.identity = QLabel(self.card)
        self.identity.setWordWrap(True)
        self.available = QLabel(self.card)
        self.check = QPushButton("Check for updates", self.card)
        self.update = QPushButton("Update firmware", self.card)
        self.update.setObjectName("primaryButton")
        row = QHBoxLayout()
        row.addWidget(self.check)
        row.addWidget(self.update)
        self.status = QLabel(self.card)
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        self.progress = QProgressBar(self.card)
        self.progress.hide()
        self.cancel = QPushButton("Cancel update", self.card)
        self.cancel.hide()
        self.details = FirmwareDetails(self.card)
        for item in (title, self.identity, self.available):
            card.addWidget(item)
        card.addLayout(row)
        for item in (self.status, self.progress, self.cancel, self.details):
            card.addWidget(item)
        center = QHBoxLayout()
        center.addStretch()
        center.addWidget(self.card, 1)
        center.addStretch()
        layout.addLayout(center)
        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.check.clicked.connect(self._check)
        self.update.clicked.connect(self._update)
        self.cancel.clicked.connect(self._cancel)
        self.store.changed.connect(self._changed)
        self.releases.changed.connect(self._changed)
        self.releases.downloaded.connect(self._downloaded)
        self.refresh()

    @Slot(str)
    def _changed(self, device):
        if device == self.context.device_id:
            self.refresh()

    def refresh(self):
        state = self.store.state(self.context.device_id)
        remote = self.releases.state(self.context.device_id)
        if not state.connected:
            self.pending_update = False
        supported = state.connected and state.identity is not None and SMP_SERVICE in state.services
        release = remote.release or {}
        newer = bool(release.get("asset") and state.version and
                     version_tuple(release["version"]) > version_tuple(state.version))
        busy = state.active or remote.active
        self.identity.setText("Installed version  " + display_version(state.version))
        self.available.setText("Available version  " + display_version(release.get("version", "")))
        self.available.setVisible(bool(release.get("version")))
        self.check.setEnabled(supported and not busy)
        self.update.setEnabled(supported and not busy and newer)
        self.cancel.setVisible((state.active and state.cancellable) or
                               (remote.active and remote.action == "download"))
        self.cancel.setEnabled(state.cancellable if state.active else True)
        self.progress.setVisible(busy)
        if remote.active and remote.action == "check":
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(state.progress if state.active else remote.progress)
        if state.active:
            message = state.message
        elif remote.active:
            message = remote.message
        elif state.log and state.updated_at > remote.updated_at:
            message = "Firmware updated successfully." if state.message.startswith("Update completed") else state.message
        elif not state.connected:
            message = "Connect your board to check for updates."
        elif release.get("version") and not newer:
            message = "You're up to date."
        else:
            message = remote.message
        self.status.setText(message)
        self.details.set_lines(remote.log + state.log)

    def _check(self):
        state = self.store.state(self.context.device_id)
        try:
            self.releases.check(self.context.device_id, state.version)
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))

    def _update(self):
        self.pending_update = True
        try:
            self.releases.download(self.context.device_id)
        except (OSError, ValueError) as exc:
            self.pending_update = False
            self.status.setText(str(exc))

    @Slot(str, str)
    def _downloaded(self, key, path):
        if key != self.context.device_id or not self.pending_update:
            return
        self.pending_update = False
        state = self.store.state(key)
        release = self.releases.state(key).release or {}
        if state.connected and not state.active and version_tuple(release["version"]) > version_tuple(state.version):
            self.context.controller.update_firmware(key, path)

    def _cancel(self):
        self.pending_update = False
        if self.releases.state(self.context.device_id).active:
            self.releases.cancel(self.context.device_id)
        else:
            self.context.controller.cancel_firmware(self.context.device_id)

FEATURE = FeatureDefinition(
    id="firmware", title="Firmware", factory=FirmwarePanel,
    required_capabilities=frozenset({"firmware.info"}), order=25,
)
