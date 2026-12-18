import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.protocols.morse import MorsePlayback, Status
from nodelink.ui.morse_audio import MorseSound
from tests.gui.test_morse_gui import playing_panel

pytestmark = pytest.mark.gui


class Backend(QObject):
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.calls = []

    def set_volume(self, value):
        self.calls.append(("volume", value))

    def press(self):
        self.calls.append(("press",))

    def release(self):
        self.calls.append(("release",))

    def tone(self, enabled):
        self.calls.append(("tone", enabled))

    def stop(self):
        self.calls.append(("stop",))


def make_sound(qapp):
    sound = MorseSound(backend_factory=Backend)
    sound.resume()
    return sound


def test_sound_starts_muted_and_clicks_follow_distinct_edges(qapp):
    sound = make_sound(qapp)
    sound.report((1, 0, 0), 4, 150)
    assert sound._backend is None
    sound.set_enabled(True)
    backend = sound._backend
    assert backend.calls[-1] == ("press",)
    sound.report((1, 0, 0), 4, 150)
    assert backend.calls.count(("press",)) == 1
    sound.report((1, 0, 1), 0, 150)
    assert backend.calls[-1] == ("release",)
    sound.report((1, 0, 1), 4, 150)
    assert backend.calls[-1] == ("press",)
    # A lost gap report still releases the previous key before the next press.
    sound.report((1, 0, 2), 4, 150)
    assert backend.calls[-2:] == [("release",), ("press",)]
    sound.stop()


def test_beep_mode_mute_volume_and_hide_silence_immediately(qapp):
    sound = make_sound(qapp)
    sound.set_enabled(True)
    sound.set_mode("beep")
    backend = sound._backend
    sound.report((1, 0, 0), 1, 150)
    assert backend.calls[-1] == ("tone", True)
    sound.report((1, 0, 1), 0, 150)
    assert backend.calls[-1] == ("tone", False)
    sound.set_volume(0)
    assert backend.calls[-1] == ("volume", 0)
    sound.set_volume(45)
    assert backend.calls[-1] == ("volume", 0.45)
    sound.report((1, 0, 1), 4, 150)
    sound.set_enabled(False)
    assert backend.calls[-1] == ("stop",)
    sound.set_enabled(True)
    sound.suspend()
    count = len(backend.calls)
    sound.report((1, 0, 2), 4, 150)
    assert len(backend.calls) == count and not sound.watchdog.isActive()
    sound.deleteLater()


def test_missing_led_off_report_cannot_leave_a_continuous_beep(qapp):
    sound = make_sound(qapp)
    sound.set_enabled(True)
    sound.set_mode("beep")
    backend = sound._backend
    sound.report((1, 0, 0), 4, 50)
    assert backend.calls[-1] == ("tone", True)
    QTest.qWait(380)
    assert backend.calls[-1] == ("stop",)
    assert not sound._held and not sound.watchdog.isActive()
    sound.deleteLater()


def test_audio_failure_is_reported_without_affecting_morse_and_can_be_retried(qapp):
    def unavailable(parent):
        raise RuntimeError("No output")

    sound = MorseSound(backend_factory=unavailable)
    failures = []
    sound.error.connect(failures.append)
    sound.set_enabled(True)
    assert not sound.enabled and failures == ["No output"]
    sound._backend_factory = Backend
    sound.set_enabled(True)
    assert sound.enabled
    sound._backend.error.emit("Device removed")
    assert not sound.enabled and sound._backend is None
    sound.set_enabled(True)
    assert sound.enabled and sound._backend is not None
    sound.stop()


def test_audio_controls_and_numeric_speed_follow_the_reported_board(qapp):
    panel, controller, device = playing_panel(qapp)
    panel.show()
    qapp.processEvents()
    panel.audio._backend_factory = Backend
    assert not panel.sound_toggle.isChecked()
    assert panel.unit.text() == "150" and panel.unit.suffix() == ""
    assert panel.unit_label.text() == "ms / dot"
    panel.sound_toggle.setChecked(True)
    backend = panel.audio._backend
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 77, 0, 1))
    assert backend.calls[-1] == ("press",)
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 88, 0, 2))
    assert backend.calls.count(("press",)) == 1
    panel.volume.setValue(45)
    assert panel.volume_value.text() == "45%"
    assert backend.calls[-1] == ("volume", 0.45)
    panel.sound_style.setCurrentIndex(1)
    assert backend.calls[-1] == ("tone", True)
    panel.stop.click()
    assert backend.calls[-1] == ("stop",)
    # Late reports after requesting Stop must not restart sound.
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 1, 0, 77, 1, 3))
    assert backend.calls[-1] == ("stop",)
    panel.on_session(SessionInfo(device, SessionStatus.DISCONNECTED))
    assert backend.calls[-1] == ("stop",)
    panel.close()
    panel.deleteLater()


def test_sound_settings_are_interactive_while_muted_and_after_audio_failure(qapp):
    from PySide6.QtCore import Qt

    panel, controller, device = playing_panel(qapp)
    panel.show()
    qapp.processEvents()
    panel.audio._backend_factory = Backend
    assert not panel.sound_toggle.isChecked()
    assert panel.sound_style.isEnabled() and panel.volume.isEnabled()
    # Exercise user input, rather than programmatic setters on disabled widgets.
    panel.sound_style.setFocus()
    QTest.keyClick(panel.sound_style, Qt.Key.Key_Down)
    assert panel.sound_style.currentData() == panel.audio.mode == "beep"
    panel.volume.setFocus()
    QTest.keyClick(panel.volume, Qt.Key.Key_Right)
    assert panel.volume.value() == 31
    assert panel.volume_value.text() == "31%"
    assert panel.audio.volume == 0.31 and panel.audio._backend is None
    panel.sound_toggle.setChecked(True)
    backend = panel.audio._backend
    assert backend.calls[0] == ("volume", 0.31)
    backend.error.emit("Device removed")
    assert not panel.sound_toggle.isChecked()
    assert panel.sound_style.isEnabled() and panel.volume.isEnabled()
    QTest.keyClick(panel.volume, Qt.Key.Key_Right)
    assert panel.volume_value.text() == "32%"
    panel.sound_toggle.setChecked(True)
    assert panel.audio.enabled
    panel.sound_toggle.setChecked(False)
    assert panel.sound_style.isEnabled() and panel.volume.isEnabled()
    panel.close()
    panel.deleteLater()
