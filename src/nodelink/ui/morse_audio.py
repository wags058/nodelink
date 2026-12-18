"""Optional local audio driven by board-reported Morse edges."""

import io
import math
import random
import struct
import wave

from PySide6.QtCore import QObject, QTemporaryDir, QTimer, QUrl, Signal


def sound_wave(kind):
    """Small original PCM sounds: two mechanical ticks and a seamless 600 Hz loop."""
    if kind not in ("press", "release", "tone"):
        raise ValueError("Unknown Morse sound.")
    rate = 48000
    duration = 0.1 if kind == "tone" else 0.025
    rng = random.Random(731 if kind == "press" else 193)
    samples = bytearray()
    for index in range(round(rate * duration)):
        t = index / rate
        if kind == "tone":
            value = 0.22 * math.sin(2 * math.pi * 600 * t)
        else:
            # A sounder arm hits its stop: a broadband impact, several
            # damped metal/body resonances, then two small contact bounces.
            pitch_scale = 1.0 if kind == "press" else 1.38
            impacts = ((0.0, 1.0), (0.0013, 0.22), (0.0038, 0.09))
            resonances = ((390, 0.28, 150), (920, 0.23, 230), (2180, 0.16, 380), (4700, 0.09, 950))
            value = 0.0
            for delay, strength in impacts:
                age = t - delay
                if age < 0:
                    continue
                attack = min(1.0, age * rate / 3)
                impact = 0.46 * rng.uniform(-1, 1) * math.exp(-1700 * age)
                body = sum(
                    amplitude
                    * math.sin(2 * math.pi * frequency * pitch_scale * age)
                    * math.exp(-decay * age)
                    for frequency, amplitude, decay in resonances
                )
                value += strength * attack * (impact + body)
            value *= (0.75 if kind == "press" else 0.6) * min(1.0, (duration - t) / 0.003)
        samples.extend(struct.pack("<h", round(max(-1, min(1, value)) * 32767)))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(samples)
    return stream.getvalue()


class QtMorseAudio(QObject):
    error = Signal(str)
    output_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        from pathlib import Path

        from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

        self._devices = QMediaDevices(self)
        device = self._devices.defaultAudioOutput()
        if device.isNull():
            raise RuntimeError("No computer audio output is available.")
        self._device_id = device.id()
        self.output_name = device.description()
        self._folder = QTemporaryDir("nodelink-morse-audio-XXXXXX")
        if not self._folder.isValid():
            raise RuntimeError("Could not prepare Morse sounds.")
        self.effects = {}
        self._tone_requested = self._press_pending = self._failed = False
        for kind in ("press", "release", "tone"):
            path = Path(self._folder.filePath(kind + ".wav"))
            path.write_bytes(sound_wave(kind))
            effect = QSoundEffect(self)
            effect.setAudioDevice(device)
            effect.setLoopCount(QSoundEffect.Loop.Infinite.value if kind == "tone" else 1)
            effect.statusChanged.connect(self._status_changed)
            self.effects[kind] = effect
            effect.setSource(QUrl.fromLocalFile(str(path)))
        self._devices.audioOutputsChanged.connect(self._refresh_output)

    def _refresh_output(self):
        device = self._devices.defaultAudioOutput()
        if device.isNull():
            self.stop()
            self.error.emit("No computer audio output is available.")
            return
        if device.id() == self._device_id:
            return
        tone_requested = self._tone_requested
        self.stop()
        self._device_id = device.id()
        self.output_name = device.description()
        for effect in self.effects.values():
            effect.setAudioDevice(device)
        self._tone_requested = tone_requested
        self.output_changed.emit(self.output_name)
        self._status_changed()

    def _ready(self, kind):
        from PySide6.QtMultimedia import QSoundEffect

        return self.effects[kind].status() == QSoundEffect.Status.Ready

    def _status_changed(self):
        from PySide6.QtMultimedia import QSoundEffect

        if any(effect.status() == QSoundEffect.Status.Error for effect in self.effects.values()):
            self.stop()
            if not self._failed:
                self._failed = True
                self.error.emit("Could not play through the computer's audio output.")
            return
        if self._press_pending and self._ready("press"):
            self._press_pending = False
            self.effects["press"].play()
        if self._tone_requested and self._ready("tone") and not self.effects["tone"].isPlaying():
            self.effects["tone"].play()

    def set_volume(self, volume):
        for effect in self.effects.values():
            effect.setVolume(volume)

    def press(self):
        self._press_pending = not self._ready("press")
        if not self._press_pending:
            self.effects["press"].play()

    def release(self):
        self._press_pending = False
        if self._ready("release"):
            self.effects["release"].play()

    def tone(self, enabled):
        self._tone_requested = enabled
        if not enabled:
            self.effects["tone"].stop()
        elif self._ready("tone"):
            self.effects["tone"].play()

    def stop(self):
        self._tone_requested = self._press_pending = False
        for effect in self.effects.values():
            effect.stop()


class MorseSound(QObject):
    """Deduplicate reports, gate sounds, and fail silent on missing LED-off reports."""

    error = Signal(str)
    output_changed = Signal(str)

    def __init__(self, parent=None, *, backend_factory=None):
        super().__init__(parent)
        self.enabled = False
        self.mode = "clicks"
        self.volume = 0.3
        self.suspended = True
        self._backend_factory = backend_factory or QtMorseAudio
        self._backend = None
        self._held = False
        self._key = None
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.timeout.connect(self.stop)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._finish_preview)

    def _prepare(self):
        if self._backend is not None:
            return True
        try:
            self._backend = self._backend_factory(self)
            self._backend.error.connect(self._failed)
            self._backend.set_volume(self.volume)
            if hasattr(self._backend, "output_changed"):
                self._backend.output_changed.connect(self.output_changed)
            self.output_changed.emit(getattr(self._backend, "output_name", "Windows default"))
            return True
        except Exception as exc:
            self._failed(str(exc))
            return False

    def _failed(self, message):
        self.enabled = False
        self.stop()
        if self._backend is not None:
            self._backend.error.disconnect(self._failed)
            self._backend.deleteLater()
            self._backend = None
        self.error.emit(message)

    def preview(self):
        """Play a bounded local sample without enabling board playback."""
        if self._held or not self._prepare():
            return False
        self.stop()
        if self.mode == "clicks":
            self._backend.press()
            self._preview_timer.start(100)
        else:
            self._backend.tone(True)
            self._preview_timer.start(300)
        return True

    def _finish_preview(self):
        if self._backend is not None:
            if self.mode == "clicks":
                self._backend.release()
            else:
                self._backend.stop()

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if not self.enabled:
            self._preview_timer.stop()
            if self._backend is not None:
                self._backend.stop()
        elif self._prepare() and self._held and not self.suspended:
            self._press()

    def set_mode(self, mode):
        if mode not in ("clicks", "beep"):
            raise ValueError("Unknown Morse sound mode.")
        if self.mode == mode:
            return
        self._preview_timer.stop()
        if self._backend is not None:
            self._backend.stop()
        self.mode = mode
        if self.enabled and self._held and not self.suspended:
            self._press()

    def set_volume(self, percent):
        self.volume = max(0, min(100, percent)) / 100
        if self._backend is not None:
            self._backend.set_volume(self.volume)

    def _press(self):
        if not self.enabled or self._backend is None:
            return
        if self.mode == "clicks":
            self._backend.press()
        else:
            self._backend.tone(True)

    def _release(self):
        if not self.enabled or self._backend is None:
            return
        if self.mode == "clicks":
            self._backend.release()
        else:
            self._backend.tone(False)

    def report(self, key, mask, unit_ms):
        if self.suspended:
            return
        if mask not in (0, 1, 4):
            self.stop()
            return
        if not mask:
            if self._held:
                self._release()
            self._held = False
            self._key = None
            self.watchdog.stop()
            return
        if self._held and key == self._key:
            return
        if self._held:
            self._release()
        self._held, self._key = True, key
        self._press()
        self.watchdog.start((3 if mask == 1 else 1) * unit_ms + 250)

    def stop(self):
        self._preview_timer.stop()
        self.watchdog.stop()
        self._held = False
        self._key = None
        if self._backend is not None:
            self._backend.stop()

    def suspend(self):
        self.suspended = True
        self.stop()

    def resume(self):
        self.suspended = False
