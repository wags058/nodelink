import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.features._lumaseq_preview_model import PreviewClock
from nodelink.features._lumaseq_waveform import LumaSeqWaveform
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController

pytestmark = pytest.mark.gui


def test_timer_runs_only_while_visible_and_reported_running(qapp):
    now = [0.0]
    preview = LumaSeqWaveform(clock=lambda: now[0])
    try:
        preview.set_state(SequencerState(SequencerMode.CHASE, True, 500, 1))
        assert not preview.timer.isActive()
        preview.show()
        qapp.processEvents()
        assert preview.timer.isActive()
        now[0] = 0.75
        assert preview.model.current_mask == 2
        assert not preview.grab().isNull()
        preview.hide()
        assert not preview.timer.isActive()
        now[0] = 1.25
        preview.show()
        assert preview.timer.isActive()
        assert preview.model.current_mask == 4
        preview.set_state(SequencerState(SequencerMode.CHASE, False, 500, 2))
        assert not preview.timer.isActive()
        assert preview.model.current_mask == 0
        assert not preview.grab().isNull()
        preview.clear()
        assert preview.model.state is None
        assert not preview.grab().isNull()
    finally:
        preview.close()


@pytest.fixture
def window_pair(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    devices = FakeTransport().devices
    now = [0.0]
    for device in devices:
        controller.session_changed.emit(
            SessionInfo(
                device,
                SessionStatus.CONNECTED,
                frozenset({"lumaseq.state", "lumaseq.commands"}),
                ("lumaseq",),
            )
        )
        window.workspaces[device.id].panels["lumaseq"].waveform.model = PreviewClock(lambda: now[0])
    try:
        yield window, controller, devices, now
    finally:
        window.close()
        qapp.processEvents()


def test_pending_dropdowns_and_start_do_not_change_preview_before_feedback(window_pair):
    window, controller, (a, b), now = window_pair
    state = SequencerState(SequencerMode.CHASE, True, 200, 1)
    controller.state_changed.emit(a.id, "lumaseq", state)
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    panel = window.workspaces[a.id].panels["lumaseq"]
    now[0] = 0.5
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    QTest.keyClick(panel.controls.speed_combo, Qt.Key.Key_Down)
    assert panel.waveform.model.state == state
    assert panel.waveform.model.elapsed_ms == 500
    assert controller.calls == []
    QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
    assert panel.waveform.model.state == state
    reported = SequencerState(SequencerMode.PAIRS, True, 300, 2)
    controller.state_changed.emit(a.id, "lumaseq", reported)
    assert panel.waveform.model.state == reported
    assert panel.waveform.model.elapsed_ms == 0


def test_previews_are_independent_and_hidden_tabs_do_not_animate(window_pair):
    window, controller, (a, b), now = window_pair
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 200, 1)
    )
    controller.state_changed.emit(
        b.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 500, 1)
    )
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    a_preview = window.workspaces[a.id].panels["lumaseq"].waveform
    b_preview = window.workspaces[b.id].panels["lumaseq"].waveform
    assert a_preview.timer.isActive()
    assert not b_preview.timer.isActive()
    now[0] = 0.5
    assert a_preview.model.current_mask == 4
    assert b_preview.model.current_mask == 10
    window.select_device(b.id)
    window.tabs.setCurrentIndex(1)
    assert b_preview.timer.isActive()
    assert not a_preview.timer.isActive()
    controller.session_changed.emit(SessionInfo(b, SessionStatus.DISCONNECTED))
    assert b_preview.model.state is None
    assert not b_preview.timer.isActive()
    assert a_preview.model.state is not None


def test_read_only_board_can_still_display_its_reported_pattern(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    device = FakeTransport().devices[0]
    try:
        controller.session_changed.emit(
            SessionInfo(
                device,
                SessionStatus.CONNECTED,
                frozenset({"lumaseq.state"}),
                ("lumaseq",),
            )
        )
        reported = SequencerState(SequencerMode.PAIRS, False, 1000, 1)
        controller.state_changed.emit(device.id, "lumaseq", reported)
        panel = window.workspaces[device.id].panels["lumaseq"]
        assert panel.waveform.model.state == reported
        assert not panel.controls.start_button.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_preview_history_keeps_old_mode_when_reported_settings_change(window_pair):
    window, controller, (a, b), now = window_pair
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.CHASE, True, 500, 1)
    )
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    preview = window.workspaces[a.id].panels["lumaseq"].waveform
    assert preview.model.snapshot().segments == ()
    now[0] = 1.25
    old = preview.model.snapshot().segments
    controller.state_changed.emit(
        a.id, "lumaseq", SequencerState(SequencerMode.PAIRS, True, 200, 2)
    )
    assert preview.model.snapshot().segments == old
    now[0] = 1.75
    assert preview.model.snapshot().segments[:3] == old
    assert not preview.grab().isNull()
