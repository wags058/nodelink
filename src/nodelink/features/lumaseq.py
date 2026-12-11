"""LumaSeq controls, reported settings, and an illustrative timing display."""

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from nodelink.core.contracts import SessionStatus
from nodelink.features._lumaseq_controls import LumaSeqControls
from nodelink.features._lumaseq_waveform import LumaSeqWaveform
from nodelink.protocols.lumaseq import SequencerMode
from nodelink.ui.feature import FeatureDefinition, FeaturePanel


class LumaSeqPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.device_id = context.device_id
        self.verifications = context.controller.verifications
        content = QWidget(self)
        title = QLabel("LumaSeq", content)
        title.setObjectName("featureTitle")
        self.connection_label = QLabel("Waiting for board state", content)
        self.connection_label.setObjectName("muted")
        heading = QHBoxLayout()
        heading.addWidget(title)
        heading.addStretch()
        heading.addWidget(self.connection_label)

        self.mode_label = QLabel("--", content)
        self.running_label = QLabel("--", content)
        self.interval_label = QLabel("--", content)
        strip = QFrame(content)
        strip.setObjectName("statusStrip")
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(18, 10, 18, 10)
        strip_layout.setSpacing(20)
        for caption, value in (
            ("REPORTED PATTERN", self.mode_label),
            ("PLAYBACK", self.running_label),
            ("STEP INTERVAL", self.interval_label),
        ):
            group = QVBoxLayout()
            group.setSpacing(3)
            label = QLabel(caption, strip)
            label.setObjectName("controlCaption")
            value.setObjectName("compactMetric")
            value.setWordWrap(True)
            group.addWidget(label)
            group.addWidget(value)
            strip_layout.addLayout(group, 1)

        self.controls = LumaSeqControls(content)
        self.verifications.changed.connect(self._verification_changed)
        self._verification_changed(self.device_id)
        self.controls.command_requested.connect(
            lambda payload: context.send_command("lumaseq", payload)
        )
        self.controls.start_requested.connect(
            lambda payloads: context.send_commands("lumaseq", payloads)
        )
        self.waveform = LumaSeqWaveform(content)
        note = QLabel(
            "Choose settings, then press Start. Timing source is shown above the waveform.", content
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        layout.addLayout(heading)
        layout.addWidget(strip)
        layout.addWidget(self.controls)
        layout.addWidget(self.waveform, 1)
        layout.addWidget(note)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    @Slot(str)
    def _verification_changed(self, device_id):
        if device_id == self.device_id:
            self.controls.set_locked(self.verifications.active(device_id))

    def on_session(self, info):
        connected = info.status == SessionStatus.CONNECTED
        self.controls.set_available(
            connected and "lumaseq.commands" in info.capabilities
        )
        self.connection_label.setText(
            "Settings reported by board" if connected else info.status.value
        )
        if connected:
            self.waveform.set_timing_available("lumaseq.timing" in info.capabilities)
        if not connected:
            for label in (self.mode_label, self.running_label, self.interval_label):
                label.setText("--")
            self.waveform.clear()

    def on_state(self, profile_id, state):
        if profile_id == "lumaseq.timing":
            self.waveform.set_timing(state)
            return
        if profile_id != "lumaseq":
            return
        self.mode_label.setText(
            "Chase" if state.mode == SequencerMode.CHASE else "Alternating pairs"
        )
        self.running_label.setText("Running" if state.running else "Stopped")
        self.interval_label.setText(f"{state.interval_ms} ms")
        self.controls.update_state(state)
        self.waveform.set_state(state)


FEATURE = FeatureDefinition(
    "lumaseq", "LumaSeq", LumaSeqPanel,
    required_capabilities=frozenset({"lumaseq.state"}),
    order=10,
)
