"""Microphone -> board inference -> text; the desktop never classifies letters."""

import secrets
import zlib

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from nodelink.core.contracts import SessionStatus
from nodelink.protocols.morse_receive import packets
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.morse_microphone import Microphone


class MorseReceivePanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.ready = False
        self.pending = None
        self.queue = []
        self.sequence = secrets.randbelow(65535)
        self.mic = Microphone(self)
        self.mic.frame.connect(self._frame)
        self.mic.error.connect(self._error)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(
            lambda: self._error("Board inference timed out; reconnect and try again")
        )

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Morse receive"))
        layout.addWidget(
            QLabel("Choose the incoming tone and speed. This model receives A–Z and 0–9.")
        )
        self.device = QComboBox(self)
        self.devices = QMediaDevices.audioInputs()
        for device in self.devices:
            self.device.addItem(device.description())
        layout.addWidget(self.device)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tone"))
        self.tone = QSpinBox(self)
        self.tone.setRange(100, 3000)
        self.tone.setValue(600)
        self.tone.setSuffix(" Hz")
        row.addWidget(self.tone)
        row.addWidget(QLabel("Sending speed"))
        self.speed = QSpinBox(self)
        self.speed.setRange(7, 15)
        self.speed.setValue(8)
        self.speed.setSuffix(" WPM")
        row.addWidget(self.speed)
        self.start = QPushButton("Start listening", self)
        self.start.setEnabled(False)
        self.start.clicked.connect(self._toggle)
        row.addWidget(self.start)
        layout.addLayout(row)
        self.level = QProgressBar(self)
        self.level.setRange(0, 100)
        self.mic.level.connect(lambda value: self.level.setValue(round(value * 100)))
        layout.addWidget(self.level)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("Decoded text from the board appears here")
        layout.addWidget(self.text)
        clear = QPushButton("Clear text", self)
        clear.clicked.connect(self.text.clear)
        layout.addWidget(clear)
        self.status = QLabel("Connect a board with Morse receive firmware", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.destroyed.connect(self.mic.stop)

    def _toggle(self):
        if self.mic.source is not None:
            self._stop()
            self.status.setText("Stopped")
            return
        if self.device.currentIndex() < 0:
            self._error("No microphone is available")
            return
        self.context.send_command("morse_receive", b"\x04\x00\x00")
        self.mic.start(
            self.devices[self.device.currentIndex()], self.tone.value(), self.speed.value()
        )
        if self.mic.source is not None:
            self.start.setText("Stop listening")
            self.status.setText("Listening; inference runs on the board")
            for widget in (self.device, self.tone, self.speed):
                widget.setEnabled(False)

    def _stop(self):
        self.mic.stop()
        self.timer.stop()
        self.pending = None
        self.queue.clear()
        self.start.setText("Start listening")
        for widget in (self.device, self.tone, self.speed):
            widget.setEnabled(True)
        if self.ready:
            self.context.send_command("morse_receive", b"\x04\x00\x00")

    def _error(self, message):
        self._stop()
        self.status.setText(message)

    def _frame(self, data, word):
        if len(self.queue) >= 4:
            self._error("Board cannot keep up with microphone input")
            return
        self.queue.append((data, word))
        self._send()

    def _send(self):
        if self.pending is not None or not self.queue or not self.ready:
            return
        data, word = self.queue.pop(0)
        self.sequence = (self.sequence + 1) & 65535
        self.pending = (self.sequence, zlib.crc32(data), word)
        self.context.send_commands("morse_receive", packets(self.sequence, data))
        self.timer.start()
        self.status.setText("Decoding on the board...")

    def on_session(self, info):
        self.ready = info.status == SessionStatus.CONNECTED and "morse_receive" in info.capabilities
        self.start.setEnabled(self.ready)
        if not self.ready:
            self._stop()
            self.status.setText("Board disconnected")

    def on_state(self, profile_id, state):
        if profile_id != "morse_receive" or self.pending is None or state.status != 1:
            return
        sequence, checksum, word = self.pending
        if state.sequence != sequence or state.checksum != checksum:
            return
        if state.model != 1:
            self._error("Board reported an unsupported model; update the receive firmware")
            return
        self.timer.stop()
        self.pending = None
        cursor = self.text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if word and self.text.toPlainText() and not self.text.toPlainText().endswith(" "):
            cursor.insertText(" ")
        cursor.insertText(state.character)
        self.text.setTextCursor(cursor)
        self.status.setText(f"Board returned {state.character} in {state.milliseconds} ms")
        self._send()


FEATURE = FeatureDefinition(
    id="morse_receive",
    title="Morse receive",
    factory=MorseReceivePanel,
    required_capabilities=frozenset({"morse_receive"}),
    order=13,
)
