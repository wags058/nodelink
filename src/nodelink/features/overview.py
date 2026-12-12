from PySide6.QtWidgets import QFormLayout, QFrame, QLabel, QVBoxLayout

from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.widgets import wrapped_label


class OverviewPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        title = QLabel("Device overview", self)
        title.setObjectName("pageTitle")
        description = QLabel("Connection details and available firmware features.", self)
        description.setObjectName("muted")
        card = QFrame(self)
        card.setObjectName("card")
        self.name_label = QLabel(card)
        self.address_label = QLabel(card)
        self.status_label = QLabel(card)
        self.profiles_label = QLabel(card)
        self.services_label = wrapped_label("", card)
        form = QFormLayout(card)
        form.setContentsMargins(26, 26, 26, 26)
        form.setVerticalSpacing(20)
        form.setHorizontalSpacing(32)
        form.addRow("Device", self.name_label)
        form.addRow("Address", self.address_label)
        form.addRow("Connection", self.status_label)
        form.addRow("Firmware profiles", self.profiles_label)
        form.addRow("BLE services", self.services_label)
        for row in range(form.rowCount()):
            label = form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget()
            label.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 30, 32, 28)
        layout.setSpacing(18)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(8)
        layout.addWidget(card)
        layout.addStretch()

    def on_session(self, info):
        self.name_label.setText(info.device.name)
        self.address_label.setText(info.device.address)
        self.status_label.setText(info.status.value)
        self.profiles_label.setText(", ".join(info.profile_ids) or "No recognized profile")
        self.services_label.setText("\n".join(info.services) or "--")


FEATURE = FeatureDefinition("overview", "Overview", OverviewPanel, order=0)
