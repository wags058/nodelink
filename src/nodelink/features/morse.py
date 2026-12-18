"""A simple message composer with board-reported Morse output."""

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from nodelink.core.contracts import SessionStatus
from nodelink.protocols.lumaseq import is_newer_revision
from nodelink.protocols.morse import (
    UINT32_MASK,
    MorsePlayback,
    MorseState,
    Status,
    build_morse_preview,
)
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.morse_audio import MorseSound
from nodelink.ui.widgets import scroll_content, wrapped_label


class MorsePanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.connected = self.ready = self.active = False
        self.state = None
        self.audio = MorseSound(self)
        self.audio.error.connect(self._audio_failed)
        self.destroyed.connect(self.audio.stop)
        self._audio_stopping = False
        self._preview_model = build_morse_preview("")
        self._position = None
        self._playback_run_id = None
        self._reported_completed = 0
        self._position_available = False
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(14)
        title = QLabel("Morse code", content)
        title.setObjectName("featureTitle")
        layout.addWidget(title)

        card = QFrame(content)
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(22, 20, 22, 20)
        form.setSpacing(10)
        lamps = QHBoxLayout()
        self.dash = QLabel("LED0   —   DASH", card)
        self.dot = QLabel("LED2   ·   DOT", card)
        for lamp in (self.dash, self.dot):
            lamp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lamp.setObjectName("compactMetric")
            lamps.addWidget(lamp, 1)
        form.addLayout(lamps)
        self.message = QPlainTextEdit(card)
        self.message.setPlaceholderText("Type your message here…")
        self.message.setFixedHeight(120)
        self.message.setAccessibleName("Message")
        self.message.setMaximumBlockCount(0)
        self.message.setTabChangesFocus(True)
        form.addWidget(self.message)
        preview_title = QLabel("Morse preview", card)
        preview_title.setObjectName("controlCaption")
        form.addWidget(preview_title)
        self.preview = QPlainTextEdit(card)
        self.preview.setReadOnly(True)
        self.preview.setMaximumBlockCount(0)
        self.preview.setFixedHeight(100)
        preview_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        preview_font.setPointSize(14)
        self.preview.setFont(preview_font)
        self.preview.setStyleSheet("font-size: 16pt;")
        self.preview.setAccessibleName("Morse conversion")
        self.preview.setPlaceholderText("Your message in dots and dashes")
        self.preview.setToolTip("Spaces separate letters. / separates words.")
        form.addWidget(self.preview)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(100)
        self.preview_timer.timeout.connect(self._refresh_preview)
        self.message.textChanged.connect(self._message_changed)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Playback speed", card))
        self.unit = QSpinBox(card)
        self.unit.setRange(50, 1000)
        self.unit.setValue(150)
        self.unit.setMinimumWidth(70)
        self.unit.setAccessibleName("Playback speed in milliseconds per dot")
        self.unit.setToolTip("Lower values play faster. A dash lasts three dots.")
        controls.addWidget(self.unit)
        self.unit_label = QLabel("ms / dot", card)
        self.unit_label.setObjectName("muted")
        controls.addWidget(self.unit_label)
        controls.addStretch()
        self.send = QPushButton("Send message", card)
        self.send.setObjectName("primaryButton")
        self.stop = QPushButton("Stop", card)
        self.send.clicked.connect(self._send)
        self.stop.clicked.connect(self._stop)
        controls.addWidget(self.send)
        controls.addWidget(self.stop)
        form.addLayout(controls)
        sound_row = QHBoxLayout()
        self.sound_toggle = QCheckBox("Sound", card)
        self.sound_toggle.setToolTip(
            "Play through the computer's default audio output while this tab is open."
        )
        self.sound_style = QComboBox(card)
        self.sound_style.addItem("Clicks", "clicks")
        self.sound_style.addItem("Beep", "beep")
        self.sound_style.setAccessibleName("Morse sound style")
        self.sound_style.currentIndexChanged.connect(
            lambda: self.audio.set_mode(self.sound_style.currentData())
        )
        self.volume = QSlider(Qt.Orientation.Horizontal, card)
        self.volume.setRange(0, 100)
        self.volume.setValue(30)
        self.volume.setMaximumWidth(160)
        self.volume.setAccessibleName("Morse sound volume")
        self.volume_value = QLabel("30%", card)
        self.volume_value.setMinimumWidth(38)
        self.volume.valueChanged.connect(self._set_volume)
        self.sound_toggle.toggled.connect(self._set_sound_enabled)
        sound_row.addWidget(self.sound_toggle)
        sound_row.addWidget(self.sound_style)
        sound_row.addWidget(QLabel("Volume", card))
        sound_row.addWidget(self.volume, 1)
        sound_row.addWidget(self.volume_value)
        self.test_sound = QPushButton("Test sound", card)
        self.test_sound.setAccessibleName("Test Morse sound")
        self.test_sound.clicked.connect(self._test_sound)
        sound_row.addWidget(self.test_sound)
        sound_row.addStretch()
        form.addLayout(sound_row)
        self.audio_output = wrapped_label("Output: Windows default", card, role="muted")
        form.addWidget(self.audio_output)
        self.audio.output_changed.connect(lambda name: self.audio_output.setText("Output: " + name))
        self.sound_error = wrapped_label("", card, role="muted")
        self.sound_error.hide()
        form.addWidget(self.sound_error)
        self.progress = QProgressBar(card)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        form.addWidget(self.progress)
        self.status = wrapped_label("Waiting for board state", card, role="muted")
        form.addWidget(self.status)
        layout.addWidget(card)
        layout.addStretch()
        scroll_content(self, content)
        context.controller.morse_progress.connect(self._on_progress)
        self._availability()
        self._lamps(0)

    def _test_sound(self):
        self.sound_error.hide()
        self.audio.preview()

    def _set_sound_enabled(self, enabled):
        self.sound_error.hide()
        self.audio.set_enabled(enabled)

    def _set_volume(self, percent):
        self.volume_value.setText(f"{percent}%")
        self.audio.set_volume(percent)

    def _audio_failed(self, message):
        with QSignalBlocker(self.sound_toggle):
            self.sound_toggle.setChecked(False)
        self.sound_error.setText("Sound unavailable: " + message)
        self.sound_error.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.audio.resume()

    def hideEvent(self, event):
        self.audio.suspend()
        super().hideEvent(event)

    def _report_audio(self, run_id, character, symbol, mask):
        if self.active and not self._audio_stopping and run_id == self._playback_run_id:
            self.audio.report((run_id, character, symbol), mask, self.unit.value())
        else:
            self.audio.stop()

    def _message_changed(self):
        self._clear_highlight()
        self._availability()
        self.preview_timer.start()

    def _refresh_preview(self):
        self.preview_timer.stop()
        self._clear_highlight()
        self._preview_model = build_morse_preview(self.message.toPlainText())
        self.preview.setPlainText(self._preview_model.text)

    def _clear_highlight(self):
        self.preview.setExtraSelections([])

    def _highlight_current(self):
        position = self._position
        if (
            not self.active
            or position is None
            or position.run_id != self._playback_run_id
            or not position.mask
        ):
            self._clear_highlight()
            return
        # Unwrap the firmware counter relative to the host's cumulative progress.
        reference = self._reported_completed
        delta = ((position.character - reference + 0x80000000) & UINT32_MASK) - 0x80000000
        character = reference + delta
        span = self._preview_model.symbol_range(character, position.symbol, position.mask)
        if character < reference or span is None:
            self._clear_highlight()
            return
        start, code = self._preview_model.letters[character]
        group = QTextEdit.ExtraSelection()
        group.cursor = QTextCursor(self.preview.document())
        group.cursor.setPosition(start)
        group.cursor.setPosition(start + len(code), QTextCursor.MoveMode.KeepAnchor)
        group_color = QColor("#38bfae")
        group_color.setAlpha(45)
        group.format.setBackground(group_color)
        current = QTextEdit.ExtraSelection()
        current.cursor = QTextCursor(self.preview.document())
        current.cursor.setPosition(span[0])
        current.cursor.setPosition(span[1], QTextCursor.MoveMode.KeepAnchor)
        current.format.setBackground(QColor("#38bfae"))
        current.format.setForeground(QColor("#0d252b"))
        current.format.setFontWeight(QFont.Weight.Bold)
        self.preview.setExtraSelections([group, current])
        cursor = QTextCursor(self.preview.document())
        cursor.setPosition(span[0])
        self.preview.setTextCursor(cursor)
        self.preview.ensureCursorVisible()

    def _availability(self):
        board_busy = self.state is not None and self.state.active
        self.send.setEnabled(
            self.connected
            and self.ready
            and not self.active
            and not board_busy
            and self.message.document().characterCount() > 1
        )
        self.stop.setEnabled(self.connected and self.active)
        self.message.setReadOnly(self.active)
        self.unit.setEnabled(not self.active)
        self.test_sound.setEnabled(not self.active)

    def _lamps(self, mask):
        for label, bit in ((self.dash, 1), (self.dot, 4)):
            label.setStyleSheet(
                "color: #38bfae; font-weight: 700;"
                if mask & bit
                else "color: #8194a8; font-weight: 600;"
            )

    def _send(self):
        self.audio.stop()
        self._audio_stopping = False
        self._refresh_preview()
        self._position = None
        self._playback_run_id = None
        self._reported_completed = 0
        self.active = True
        self.progress.setValue(0)
        self.status.setText("Preparing message…")
        self._availability()
        self.context.controller.start_morse(
            self.context.device_id, self.message.toPlainText(), self.unit.value()
        )

    def _stop(self):
        self._audio_stopping = True
        self.audio.stop()
        self.stop.setEnabled(False)
        self.status.setText("Stopping…")
        self.context.controller.stop_morse(self.context.device_id)

    def _on_progress(self, event):
        if event["device_id"] != self.context.device_id or not self.connected:
            return
        self.active = event["active"]
        if event.get("run_id") is not None:
            self._playback_run_id = event["run_id"]
        self._reported_completed = max(self._reported_completed, event["completed"])
        total = event["total"]
        self.progress.setValue(min(1000, event["completed"] * 1000 // total) if total else 0)
        self.status.setText(event["message"])
        if not self.active:
            self.audio.stop()
            self._lamps(0)
        self._highlight_current()
        self._availability()

    def on_session(self, info):
        self.connected = info.status == SessionStatus.CONNECTED and "morse" in info.capabilities
        self._position_available = "morse.playback" in info.capabilities
        if not self.connected:
            self.audio.stop()
            self.ready = self.active = False
            self.state = None
            self._position = None
            self._playback_run_id = None
            self._clear_highlight()
            self._lamps(0)
            self.status.setText("Board offline · playback stopped")
        elif not self.ready:
            self.status.setText("Waiting for board state")
        self._availability()

    def on_state(self, profile_id, state):
        if profile_id == "morse.playback" and isinstance(state, MorsePlayback):
            if not self.connected:
                return
            if (
                self.active
                and self._playback_run_id is not None
                and state.run_id != self._playback_run_id
            ):
                return
            if self._position is not None and not is_newer_revision(
                state.revision, self._position.revision
            ):
                return
            self._position = state
            self._report_audio(state.run_id, state.character, state.symbol, state.mask)
            self._lamps(state.mask)
            self._highlight_current()
            return
        if profile_id != "morse" or not isinstance(state, MorseState) or not self.connected:
            return
        self.ready = True
        self.state = state
        if not self._position_available:
            self._report_audio(state.run_id, state.completed, state.mask, state.mask)
            self._lamps(state.mask)
        if not self.active:
            self.status.setText(
                {
                    Status.IDLE: "Ready",
                    Status.COMPLETE: "Complete",
                    Status.STOPPED: "Stopped",
                    Status.ERROR: "The board rejected the stream.",
                }.get(state.status, "Playing on board")
            )
        self._availability()


FEATURE = FeatureDefinition(
    "morse",
    "Morse code",
    MorsePanel,
    required_capabilities=frozenset({"morse"}),
    order=12,
)
