"""Two-action GitHub firmware updates with an optional detail log."""

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
)

from nodelink.firmware.package import SMP_SERVICE, version_tuple
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.firmware_widgets import (
    FirmwareDetails,
    FirmwareVersionPicker,
    display_version,
    firmware_card,
)
from nodelink.ui.widgets import wrapped_label


class FirmwarePanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.store = context.controller.firmware
        self.releases = context.controller.releases
        self.pending_update = False
        self.pending_version = None
        self.card, card = firmware_card(self)
        title = QLabel("Firmware updates", self.card)
        title.setObjectName("cardTitle")
        self.identity = wrapped_label("", self.card)
        self.versions = FirmwareVersionPicker(self.releases, context.device_id, self.card)
        self.check = QPushButton("Check for updates", self.card)
        self.update = QPushButton("Update firmware", self.card)
        self.update.setObjectName("primaryButton")
        row = QHBoxLayout()
        row.addWidget(self.check)
        row.addWidget(self.update)
        self.status = wrapped_label("", self.card, role="muted")
        self.progress = QProgressBar(self.card)
        self.progress.hide()
        self.cancel = QPushButton("Cancel update", self.card)
        self.cancel.hide()
        self.details = FirmwareDetails(self.card)
        for item in (title, self.identity, self.versions):
            card.addWidget(item)
        card.addLayout(row)
        for item in (self.status, self.progress, self.cancel, self.details):
            card.addWidget(item)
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
        different = bool(
            release.get("asset")
            and state.version
            and version_tuple(release["version"]) != version_tuple(state.version)
        )
        older = bool(different and version_tuple(release["version"]) < version_tuple(state.version))
        busy = state.active or remote.active
        self.identity.setText("Installed version  " + display_version(state.version))
        self.versions.refresh(enabled=not busy)
        self.update.setText("Downgrade firmware" if older else "Update firmware")
        self.check.setEnabled(supported and not busy)
        self.update.setEnabled(supported and not busy and different)
        self.cancel.setVisible(
            (state.active and state.cancellable) or (remote.active and remote.action == "download")
        )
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
            message = (
                "Firmware updated successfully."
                if state.message.startswith("Update completed")
                else state.message
            )
        elif not state.connected:
            message = "Connect your board to check for updates."
        elif release.get("version") and state.version and not different:
            message = "Selected version is already installed."
        elif older:
            message = "Earlier version selected."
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
        self.pending_version = (self.releases.state(self.context.device_id).release or {}).get(
            "version"
        )
        try:
            if not self.releases.download(self.context.device_id):
                self.pending_update = False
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
        if release.get("version") != self.pending_version:
            self.status.setText("Firmware selection changed. Select the install button again.")
            return
        if (
            state.connected
            and not state.active
            and version_tuple(release["version"]) != version_tuple(state.version)
        ):
            self.context.controller.update_firmware(key, path)

    def _cancel(self):
        self.pending_update = False
        if self.releases.state(self.context.device_id).active:
            self.releases.cancel(self.context.device_id)
        else:
            self.context.controller.cancel_firmware(self.context.device_id)


FEATURE = FeatureDefinition(
    id="firmware",
    title="Firmware",
    factory=FirmwarePanel,
    required_capabilities=frozenset({"firmware.info"}),
    order=25,
    available_offline=True,
)
