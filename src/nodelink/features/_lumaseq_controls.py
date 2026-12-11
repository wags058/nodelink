"""LumaSeq controls; the containing feature routes commands to its board."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QVBoxLayout,
)

from nodelink.protocols.lumaseq import (
    INTERVALS_MS, SequencerMode, encode_interval, encode_mode, encode_running,
)


class LumaSeqControls(QFrame):
    command_requested = Signal(bytes)
    start_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sequenceControls")
        self._available = False
        self._locked = False
        self._state = None
        self._mode_dirty = False
        self._speed_dirty = False
        self._submitted = None

        self.mode_combo = QComboBox(self)
        self.mode_combo.addItem("Chase", int(SequencerMode.CHASE))
        self.mode_combo.addItem("Alternating pairs", int(SequencerMode.PAIRS))
        self.speed_combo = QComboBox(self)
        for interval in INTERVALS_MS:
            self.speed_combo.addItem(f"{interval} ms", interval)
        self.speed_combo.setToolTip("Time between LED steps. Lower values are faster.")
        self.mode_combo.setCurrentIndex(-1)
        self.speed_combo.setCurrentIndex(-1)

        self.start_button = QPushButton("Start", self)
        self.start_button.setObjectName("primary")
        self.stop_button = QPushButton("Stop", self)
        self.mode_combo.setMinimumWidth(170)
        self.mode_combo.setMaximumWidth(250)
        self.speed_combo.setMinimumWidth(105)
        self.speed_combo.setMaximumWidth(145)
        self.start_button.setMinimumWidth(64)
        self.stop_button.setMinimumWidth(64)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        for caption, combo in (
            ("PATTERN TO START", self.mode_combo),
            ("STEP INTERVAL", self.speed_combo),
        ):
            column = QVBoxLayout()
            column.setSpacing(4)
            label = QLabel(caption, self)
            label.setObjectName("controlCaption")
            column.addWidget(label)
            column.addWidget(combo)
            layout.addLayout(column)
        layout.addStretch()
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.setAlignment(Qt.AlignmentFlag.AlignBottom)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        layout.addLayout(buttons)

        # Dropdowns edit local selections. Start is the only apply action.
        self.mode_combo.activated.connect(self._mode_selected)
        self.speed_combo.activated.connect(self._speed_selected)
        self.start_button.clicked.connect(self._start)
        self.stop_button.clicked.connect(lambda: self._send(encode_running(False)))
        self._update_enabled()

    def set_available(self, available):
        self._available = available
        if not available:
            self._state = None
            self._mode_dirty = False
            self._speed_dirty = False
            self._submitted = None
            self.mode_combo.setCurrentIndex(-1)
            self.speed_combo.setCurrentIndex(-1)
        self._update_enabled()

    def set_locked(self, locked):
        self._locked = locked
        self._update_enabled()

    def update_state(self, state):
        self._state = state
        if self._submitted is not None:
            mode, interval = self._submitted
            if state.fields == (mode, True, interval):
                # Preserve any further edits made while this Start was applying.
                self._mode_dirty = self.mode_combo.currentData() != int(mode)
                self._speed_dirty = self.speed_combo.currentData() != interval
                self._submitted = None
        if not self._mode_dirty:
            self.mode_combo.setCurrentIndex(
                self.mode_combo.findData(int(state.mode))
            )
        if not self._speed_dirty:
            self.speed_combo.setCurrentIndex(
                self.speed_combo.findData(state.interval_ms)
            )
        self._update_enabled()

    def _update_enabled(self):
        ready = self._available and self._state is not None and not self._locked
        self.mode_combo.setEnabled(ready)
        self.speed_combo.setEnabled(ready)
        self.start_button.setEnabled(ready)
        self.stop_button.setEnabled(ready and self._state.running)

    def _mode_selected(self, index):
        if index >= 0 and self._state is not None:
            self._mode_dirty = (self._submitted is not None
                                or self.mode_combo.itemData(index) != int(self._state.mode))

    def _speed_selected(self, index):
        if index >= 0 and self._state is not None:
            self._speed_dirty = (self._submitted is not None
                                 or self.speed_combo.itemData(index) != self._state.interval_ms)

    def _start(self):
        if not self._available or self._state is None or self._locked:
            return
        mode = SequencerMode(self.mode_combo.currentData())
        interval = self.speed_combo.currentData()
        # Freeze both selections while intermediate board notifications arrive.
        self._mode_dirty = self._speed_dirty = True
        self._submitted = (mode, interval)
        if self._state.fields == (mode, True, interval):
            self._mode_dirty = self._speed_dirty = False
            self._submitted = None
        self.start_requested.emit((
            encode_mode(mode), encode_interval(interval), encode_running(True),
        ))

    def _send(self, payload):
        if self._available and self._state is not None and not self._locked:
            self.command_requested.emit(payload)
