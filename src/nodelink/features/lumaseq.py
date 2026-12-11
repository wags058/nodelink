"""Live LumaSeq state, isolated from the workbench shell."""

from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout

from nodelink.core.contracts import SessionStatus
from nodelink.protocols.lumaseq import SequencerMode
from nodelink.ui.feature import FeatureDefinition, FeaturePanel


class LumaSeqPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        title = QLabel("LumaSeq", self)
        title.setObjectName("pageTitle")
        self.connection_label = QLabel("Waiting for board state", self)
        self.connection_label.setObjectName("muted")
        self.mode_label = QLabel("--", self)
        self.running_label = QLabel("--", self)
        self.interval_label = QLabel("--", self)
        grid = QGridLayout()
        grid.setSpacing(18)
        for column, (caption, value) in enumerate((
            ("PATTERN", self.mode_label),
            ("PLAYBACK", self.running_label),
            ("STEP INTERVAL", self.interval_label),
        )):
            card = QFrame(self)
            card.setObjectName("card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(22, 24, 22, 26)
            card_layout.setSpacing(18)
            label = QLabel(caption, card)
            label.setObjectName("muted")
            value.setObjectName("metricValue")
            value.setWordWrap(True)
            card_layout.addWidget(label)
            card_layout.addWidget(value)
            grid.addWidget(card, 0, column)
            grid.setColumnStretch(column, 1)
        note = QLabel(
            "Use the board buttons to change the pattern and speed.\n"
            "NodeLink follows the board's reported state in real time.", self
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 30, 32, 28)
        layout.setSpacing(20)
        layout.addWidget(title)
        layout.addWidget(self.connection_label)
        layout.addSpacing(8)
        layout.addLayout(grid)
        layout.addWidget(note)
        layout.addStretch()

    def on_session(self, info):
        connected = info.status == SessionStatus.CONNECTED
        self.connection_label.setText(
            "Live settings reported by the board" if connected else info.status.value
        )
        if not connected:
            for label in (self.mode_label, self.running_label, self.interval_label):
                label.setText("--")

    def on_state(self, profile_id, state):
        if profile_id != "lumaseq":
            return
        self.mode_label.setText(
            "Chase" if state.mode == SequencerMode.CHASE else "Alternating pairs"
        )
        self.running_label.setText("Running" if state.running else "Stopped")
        self.interval_label.setText(f"{state.interval_ms} ms")


FEATURE = FeatureDefinition(
    "lumaseq", "LumaSeq", LumaSeqPanel,
    required_capabilities=frozenset({"lumaseq.state"}),
    order=10,
)
