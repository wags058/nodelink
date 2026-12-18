"""Audio routing and local preview without speakers or a connected board."""

from enum import Enum

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from nodelink.features.morse import MorsePanel
from nodelink.ui.feature import FeatureContext
from nodelink.ui.morse_audio import MorseSound, QtMorseAudio
from tests.fakes import FakeTransport
from tests.gui.test_morse_audio import Backend
from tests.gui.test_morse_gui import Controller

pytestmark = pytest.mark.gui


class Device:
    def __init__(self, name=""):
        self.name = name

    def isNull(self):
        return not self.name

    def id(self):
        return self.name.encode()

    def description(self):
        return self.name


class Devices(QObject):
    audioOutputsChanged = Signal()
    current = Device("Speakers")

    @classmethod
    def defaultAudioOutput(cls):
        return cls.current


class Effect(QObject):
    statusChanged = Signal()

    class Status(Enum):
        Ready = 1
        Error = 2

    class Loop(Enum):
        Infinite = -2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.playing = False
        self.device_changes = 0

    def setAudioDevice(self, device):
        self.device = device
        self.device_changes += 1

    def setLoopCount(self, count):
        pass

    def setSource(self, source):
        pass

    def status(self):
        return self.Status.Ready

    def isPlaying(self):
        return self.playing

    def play(self):
        self.playing = True

    def stop(self):
        self.playing = False

    def setVolume(self, volume):
        self.volume = volume


def test_output_follows_windows_default_and_handles_no_outputs(qapp, monkeypatch):
    from PySide6 import QtMultimedia

    monkeypatch.setattr(QtMultimedia, "QMediaDevices", Devices)
    monkeypatch.setattr(QtMultimedia, "QSoundEffect", Effect)
    monkeypatch.setattr(Devices, "current", Device("Speakers"))
    audio = QtMorseAudio()
    changed, errors = [], []
    audio.output_changed.connect(changed.append)
    audio.error.connect(errors.append)
    audio.set_volume(0.42)
    audio.tone(True)
    Devices.current = Device("Headphones")
    audio._devices.audioOutputsChanged.emit()
    assert changed == ["Headphones"]
    assert audio.output_name == "Headphones"
    assert all(e.device.description() == "Headphones" for e in audio.effects.values())
    assert all(e.volume == 0.42 for e in audio.effects.values())
    assert audio.effects["tone"].isPlaying()
    audio._devices.audioOutputsChanged.emit()
    assert changed == ["Headphones"]
    assert all(e.device_changes == 2 for e in audio.effects.values())
    Devices.current = Device()
    audio._devices.audioOutputsChanged.emit()
    assert errors == ["No computer audio output is available."]
    assert not any(e.isPlaying() for e in audio.effects.values())
    audio.deleteLater()


@pytest.mark.parametrize(
    "mode, initial, finished",
    [
        ("clicks", ("press",), ("release",)),
        ("beep", ("tone", True), ("stop",)),
    ],
)
def test_local_preview_works_while_muted_and_is_bounded(qapp, mode, initial, finished):
    sound = MorseSound(backend_factory=Backend)
    sound.set_mode(mode)
    assert sound.preview()
    backend = sound._backend
    assert not sound.enabled
    assert backend.calls[-1] == initial
    QTest.qWait(350)
    assert backend.calls[-1] == finished
    assert not sound._preview_timer.isActive()
    sound.stop()
    sound.deleteLater()


def test_preview_stops_on_hide_and_is_rejected_during_board_output(qapp):
    sound = MorseSound(backend_factory=Backend)
    sound.resume()
    sound.preview()
    sound.suspend()
    backend = sound._backend
    assert not sound._preview_timer.isActive()
    assert backend.calls[-1] == ("stop",)
    sound.resume()
    sound.set_enabled(True)
    sound.report((1, 0, 0), 1, 150)
    assert not sound.preview()
    sound.stop()
    sound.deleteLater()


def test_preview_button_and_output_label_work_without_board(qapp):
    class NamedBackend(Backend):
        output_changed = Signal(str)
        output_name = "Test speakers"

    device = FakeTransport().devices[0]
    panel = MorsePanel(FeatureContext(device.id, Controller()))
    panel.audio._backend_factory = NamedBackend
    assert panel.test_sound.isEnabled()
    panel.test_sound.click()
    assert not panel.sound_toggle.isChecked()
    assert panel.audio_output.text() == "Output: Test speakers"
    assert panel.audio._backend.calls[-1] == ("press",)
    panel.audio._backend.output_changed.emit("Headphones")
    assert panel.audio_output.text() == "Output: Headphones"
    panel.audio.stop()
    panel.deleteLater()
