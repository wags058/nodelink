"""Microphone tone extraction and character framing; classification runs on the board."""

import math
import struct

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSource


class Microphone(QObject):
    frame = Signal(bytes, bool)
    level = Signal(float)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.io = None
        self.tone = 600
        self.wpm = 8
        self.buffer = bytearray()
        self._reset_framing()

    def _reset_framing(self):
        self.prefix = []
        self.samples = None
        self.silence = 0
        self.gap = self.gap_before = 999
        self.word = True
        self.peak = 0.005

    def start(self, device, tone, wpm):
        self.stop()
        self.tone, self.wpm = tone, wpm
        self._reset_framing()
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
        if not fmt.isValid() or fmt.sampleRate() < 2 * (tone + 8):
            self.error.emit("Microphone format cannot capture the selected tone")
            return
        self.source = QAudioSource(device, fmt, self)
        self.source.stateChanged.connect(self._state)
        self.io = self.source.start()
        if self.io is None:
            self.stop()
            self.error.emit("Could not open microphone")
            return
        self.io.readyRead.connect(self._read)

    @Slot()
    def _state(self):
        if self.source is not None and self.source.error().value:
            message = "Microphone error: " + str(self.source.error())
            self.stop()
            self.error.emit(message)

    def stop(self):
        source, self.source = self.source, None
        self.io = None
        if source is not None:
            source.stateChanged.disconnect(self._state)
            source.stop()
            source.deleteLater()
        self.samples = None
        self.buffer.clear()

    def _read(self):
        if self.source is None or self.io is None:
            return
        self.buffer.extend(bytes(self.io.readAll()))
        fmt = self.source.format()
        frames = round(fmt.sampleRate() / 16)
        size = frames * fmt.bytesPerFrame()
        while len(self.buffer) >= size and self.source is not None:
            raw = bytes(self.buffer[:size])
            del self.buffer[:size]
            self.accept(self._envelope(raw, fmt))

    def _envelope(self, raw, fmt):
        formats = {
            QAudioFormat.SampleFormat.Float: ("f", 4, 1),
            QAudioFormat.SampleFormat.Int16: ("h", 2, 32768),
            QAudioFormat.SampleFormat.Int32: ("i", 4, 2147483648),
            QAudioFormat.SampleFormat.UInt8: ("B", 1, 128),
        }
        if fmt.sampleFormat() not in formats:
            self.stop()
            self.error.emit("Unsupported microphone sample format")
            return 0.0
        code, width, scale = formats[fmt.sampleFormat()]
        values = struct.unpack("<" + code * (len(raw) // width), raw)
        if code == "B":
            values = [value - 128 for value in values]
        channels = fmt.channelCount()
        mono = [
            sum(values[i : i + channels]) / (channels * scale)
            for i in range(0, len(values), channels)
        ]
        # Three narrow tone detectors tolerate a small frequency mismatch.
        energy = 0.0
        for frequency in (self.tone - 8, self.tone, self.tone + 8):
            coefficient = 2 * math.cos(2 * math.pi * frequency / fmt.sampleRate())
            a = b = 0.0
            for value in mono:
                c = value + coefficient * a - b
                b, a = a, c
            energy = max(
                energy, math.sqrt(max(0, a * a + b * b - coefficient * a * b)) * 2 / len(mono)
            )
        self.peak = max(0.005, self.peak * 0.995, energy)
        value = min(1.0, energy / self.peak * 0.8) if energy > 0.001 else 0.0
        self.level.emit(value)
        return value

    def accept(self, value):
        """Frame a 16 Hz envelope at the configured speed, without decoding Morse."""
        active = value > 0.22
        dot = 19.2 / self.wpm
        self.gap = 0 if active else self.gap + 1
        if self.samples is None:
            if active:
                self.word = self.gap_before >= 5 * dot
                self.samples = self.prefix[-4:] + [value]
                self.silence = 0
            self.prefix = (self.prefix + [value])[-4:]
        else:
            self.samples.append(value)
            self.silence = 0 if active else self.silence + 1
            # At 7–15 WPM this distinguishes rounded intra-character and letter gaps.
            if self.silence >= math.ceil(2 * dot):
                data = self.samples
                self.samples, self.prefix = None, []
                if len(data) <= 64:
                    data = data + [0.0] * (64 - len(data))
                    self.frame.emit(bytes(round(min(1, max(0, x)) * 255) for x in data), self.word)
                else:
                    self.error.emit("Character exceeds the model window; check sending speed")
            elif len(self.samples) > 64:
                self.samples, self.prefix = None, []
                self.error.emit("Signal too long; check tone frequency and noise")
        self.gap_before = self.gap
