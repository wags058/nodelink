import pytest
from PySide6.QtCore import QObject, Signal

from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.features.morse import FEATURE, MorsePanel
from nodelink.protocols.morse import MorseState, Status
from nodelink.ui.feature import FeatureContext
from tests.fakes import FakeTransport

pytestmark = pytest.mark.gui


class Controller(QObject):
    morse_progress = Signal(object)

    def __init__(self):
        super().__init__()
        self.commands = []

    def start_morse(self, *args):
        self.commands.append(("start", args))

    def stop_morse(self, *args):
        self.commands.append(("stop", args))


def test_composer_send_stop_progress_and_device_isolation(qapp):
    controller = Controller()
    device = FakeTransport().devices[0]
    panel = MorsePanel(FeatureContext(device.id, controller))
    info = SessionInfo(device, SessionStatus.CONNECTED, frozenset({"morse"}))
    panel.on_session(info)
    panel.message.setPlainText("SOS")
    assert not panel.send.isEnabled()
    panel.on_state("morse", MorseState(Status.IDLE, 0, 64, 0, 0, 0, 0))
    assert panel.send.isEnabled()
    panel.send.click()
    assert controller.commands[-1] == ("start", (device.id, "SOS", 150))
    assert panel.stop.isEnabled() and panel.message.isReadOnly()
    other = dict(device_id="other", active=False, total=3, completed=3, message="wrong")
    controller.morse_progress.emit(other)
    assert panel.active and panel.status.text() != "wrong"
    panel.on_state("morse", MorseState(Status.PLAYING, 1, 62, 1, 3, 0, 1))
    assert "#38bfae" in panel.dash.styleSheet()
    panel.stop.click()
    assert controller.commands[-1] == ("stop", (device.id,))
    panel.on_state("morse", MorseState(Status.STOPPED, 0, 64, 1, 3, 1, 2))
    controller.morse_progress.emit(
        dict(device_id=device.id, active=False, total=3, completed=1, message="Stopped")
    )
    assert not panel.active and panel.send.isEnabled()
    assert panel.status.text() == "Stopped"
    panel.on_session(SessionInfo(device, SessionStatus.DISCONNECTED))
    assert not panel.send.isEnabled() and not panel.stop.isEnabled()
    panel.deleteLater()


def test_long_text_has_no_widget_limit(qapp):
    controller = Controller()
    device = FakeTransport().devices[0]
    panel = MorsePanel(FeatureContext(device.id, controller))
    message = "SOS\n" * 25000
    panel.message.setPlainText(message)
    assert panel.message.toPlainText() == message
    assert panel.message.maximumBlockCount() == 0
    assert FEATURE.required_capabilities == frozenset({"morse"})
    panel.deleteLater()


@pytest.mark.parametrize(
    "message, expected",
    [
        ("SOS", "... --- ..."),
        ("Hello", ".... . .-.. .-.. ---"),
    ],
)
def test_live_conversion_and_speed_control(qapp, message, expected):
    from PySide6.QtTest import QTest

    controller = Controller()
    device = FakeTransport().devices[0]
    panel = MorsePanel(FeatureContext(device.id, controller))
    panel.on_session(SessionInfo(device, SessionStatus.CONNECTED, frozenset({"morse"})))
    panel.on_state("morse", MorseState(Status.IDLE, 0, 64, 0, 0, 0, 0))
    panel.message.setPlainText(message)
    QTest.qWait(160)
    assert panel.preview.isReadOnly()
    assert panel.preview.toPlainText() == expected
    panel.message.clear()
    QTest.qWait(160)
    assert panel.preview.toPlainText() == ""
    panel.message.setPlainText(message)
    panel.unit.setValue(50)
    panel.send.click()
    assert panel.preview.toPlainText() == expected
    assert controller.commands[-1] == ("start", (device.id, message, 50))
    panel.deleteLater()


def playing_panel(qapp, message="SO"):
    controller = Controller()
    device = FakeTransport().devices[0]
    panel = MorsePanel(FeatureContext(device.id, controller))
    panel.on_session(
        SessionInfo(device, SessionStatus.CONNECTED, frozenset({"morse", "morse.playback"}))
    )
    panel.on_state("morse", MorseState(Status.IDLE, 0, 64, 0, 0, 0, 0))
    panel.message.setPlainText(message)
    panel.send.click()
    controller.morse_progress.emit(
        dict(
            device_id=device.id,
            run_id=77,
            active=True,
            total=len(message),
            completed=0,
            message="Playing",
        )
    )
    return panel, controller, device


def test_highlight_uses_reported_symbol_even_if_intermediate_reports_are_missing(qapp):
    from nodelink.protocols.morse import MorsePlayback

    panel, controller, device = playing_panel(qapp)
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 77, 0, 1))
    selections = panel.preview.extraSelections()
    assert selections[0].cursor.selectedText() == "..."
    assert selections[1].cursor.selectionStart() == 0
    # Skip directly to the third dot: no local timer or edge counting is involved.
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 2, 77, 0, 5))
    assert panel.preview.extraSelections()[1].cursor.selectionStart() == 2
    assert "#38bfae" in panel.dot.styleSheet()
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 1, 1, 77, 1, 8))
    selections = panel.preview.extraSelections()
    assert selections[0].cursor.selectedText() == "---"
    assert selections[1].cursor.selectionStart() == 5
    assert selections[1].cursor.selectedText() == "-"
    assert "#38bfae" in panel.dash.styleSheet()
    # Stale reports and other run IDs must not move the current highlight.
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 77, 0, 7))
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 88, 0, 10))
    assert panel.preview.extraSelections()[1].cursor.selectionStart() == 5
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 0, 2, 77, 1, 9))
    assert panel.preview.extraSelections() == []
    assert "#8194a8" in panel.dash.styleSheet()
    panel.deleteLater()


def test_highlight_clears_on_completion_disconnect_and_text_edits(qapp):
    from nodelink.protocols.morse import MorsePlayback

    panel, controller, device = playing_panel(qapp)
    report = MorsePlayback(Status.PLAYING, 4, 1, 77, 0, 1)
    panel.on_state("morse.playback", report)
    assert panel.preview.extraSelections()
    controller.morse_progress.emit(
        dict(device_id=device.id, run_id=77, active=False, total=2, completed=2, message="Complete")
    )
    assert panel.preview.extraSelections() == []
    panel.message.setPlainText("New text")
    assert panel.preview.extraSelections() == []
    panel.on_session(SessionInfo(device, SessionStatus.DISCONNECTED))
    assert panel.preview.extraSelections() == []
    panel.deleteLater()


def test_highlight_follows_long_preview_without_truncating_it(qapp):
    from nodelink.protocols.morse import MorsePlayback

    panel, controller, device = playing_panel(qapp, "SOS " * 300)
    panel.resize(900, 650)
    panel.show()
    qapp.processEvents()
    panel.on_state("morse.playback", MorsePlayback(Status.PLAYING, 4, 0, 77, 1000, 1))
    assert panel.preview.extraSelections()[1].cursor.selectedText() == "."
    assert panel.preview.verticalScrollBar().value() > 0
    assert panel.preview.maximumBlockCount() == 0
    panel.close()
    panel.deleteLater()
