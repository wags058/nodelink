import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.features._lumaseq_preview_model import PreviewClock
from nodelink.features._lumaseq_reported_model import ReportedClock
from nodelink.features._lumaseq_waveform import LumaSeqWaveform
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.protocols.lumaseq_timing import TIMING_UUID, LedTiming
from nodelink.ui.controller import AppController
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait
from tests.timing_fakes import TimingTransport

pytestmark = pytest.mark.gui


def test_waveform_reports_board_edges_unknown_gaps_and_stale_indicators(qapp):
    now = [0.0]
    widget = LumaSeqWaveform(clock=lambda: now[0])
    try:
        widget.set_timing_available(True)
        state = SequencerState(SequencerMode.CHASE, True, 200, 1)
        widget.set_state(state)
        widget.show()
        qapp.processEvents()
        assert isinstance(widget.model, ReportedClock)
        assert widget.model.current_mask is None
        assert not widget.timer.isActive()
        assert not widget.grab().isNull()
        widget.set_timing(LedTiming(1, True, 1, 1000))
        assert widget.timer.isActive()
        now[0] = 2.0
        assert widget.model.current_mask is None
        assert widget.model.stale
        assert not widget.grab().isNull()
        widget.set_timing(LedTiming(4, True, 3, 1400))
        assert widget.model.missing_reports == 1
        assert widget.model.snapshot().segments == ()
        widget.set_timing(LedTiming(8, True, 4, 1600))
        assert widget.model.snapshot().segments == ((400, 600, 4),)
        assert widget.model.current_mask == 8
        assert not widget.grab().isNull()
        widget.hide()
        assert not widget.timer.isActive()
        widget.set_timing(LedTiming(1, True, 5, 1800))
        widget.show()
        assert widget.model.current_mask == 1
        widget.set_timing(LedTiming(0, False, 6, 1900))
        assert widget.model.current_mask == 0
        assert not widget.timer.isActive()
        widget.clear()
        assert widget.model.sample is None
        assert widget.model.snapshot().segments == ()
    finally:
        widget.close()


def test_legacy_and_timed_boards_keep_independent_sources_and_pending_controls(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    a, b = FakeTransport().devices
    try:
        for device, timing in ((a, True), (b, False)):
            capabilities = {"lumaseq.state", "lumaseq.commands"}
            if timing:
                capabilities.add("lumaseq.timing")
            controller.session_changed.emit(
                SessionInfo(
                    device,
                    SessionStatus.CONNECTED,
                    frozenset(capabilities),
                    ("lumaseq",),
                )
            )
            controller.state_changed.emit(
                device.id,
                "lumaseq",
                SequencerState(SequencerMode.CHASE, True, 200, 1),
            )
        a_panel = window.workspaces[a.id].panels["lumaseq"]
        b_panel = window.workspaces[b.id].panels["lumaseq"]
        assert isinstance(a_panel.waveform.model, ReportedClock)
        assert isinstance(b_panel.waveform.model, PreviewClock)
        window.select_device(a.id)
        window.tabs.setCurrentIndex(1)
        controller.state_changed.emit(a.id, "lumaseq.timing", LedTiming(8, True, 1, 1000))
        assert a_panel.waveform.model.current_mask == 8
        QTest.keyClick(a_panel.controls.mode_combo, Qt.Key.Key_Down)
        assert a_panel.waveform.model.current_mask == 8
        assert a_panel.waveform.model.state.mode == SequencerMode.CHASE
        assert controller.calls == []
        window.select_device(b.id)
        window.tabs.setCurrentIndex(1)
        assert not a_panel.waveform.timer.isActive()
        controller.state_changed.emit(a.id, "lumaseq.timing", LedTiming(1, True, 2, 1200))
        assert a_panel.waveform.model.current_mask == 1
        assert b_panel.waveform.model.state.interval_ms == 200
        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        assert a_panel.waveform.model.sample is None
        assert b_panel.waveform.model.state is not None
    finally:
        window.close()
        qapp.processEvents()


def test_real_worker_timing_stream_reaches_waveform_and_diagnostics_without_commands(qapp):
    transport = TimingTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                "fake:a" in window.workspaces
                and window.workspaces["fake:a"].panels["lumaseq"].waveform.model.sample is not None
            )
        )
        panel = window.workspaces["fake:a"].panels["lumaseq"]
        window.select_device("fake:a")
        window.tabs.setCurrentIndex(1)
        transport.connections["fake:a"].emit_timing(4, 1600, 8)
        qt_wait(lambda: panel.waveform.model.current_mask == 8)
        assert panel.waveform.model.missing_reports == 2
        assert any(
            event.kind == "Warning" and event.profile_id == "lumaseq.timing"
            for event in controller.diagnostics.snapshot("fake:a")
        )
        transport.connections["fake:a"].notifications[TIMING_UUID](b"bad")
        qt_wait(
            lambda: any(
                event.kind == "Error" for event in controller.diagnostics.snapshot("fake:a")
            )
        )
        assert window.sessions["fake:a"].status == SessionStatus.CONNECTED
        assert panel.controls.start_button.isEnabled()
        assert transport.connections["fake:a"].writes == []
        controller.disconnect_device("fake:a")
        qt_wait(lambda: panel.waveform.model.sample is None)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                window.workspaces["fake:a"].panels["lumaseq"] is not panel
                and window.workspaces["fake:a"].panels["lumaseq"].waveform.model.sample is not None
            )
        )
        assert window.workspaces["fake:a"].panels["lumaseq"].waveform.model.sample.sequence == 1
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()


def test_scrolling_paces_frames_independently_and_stops_on_stale(qapp):
    now = [0.0]
    widget = LumaSeqWaveform(clock=lambda: now[0])
    widget.set_timing_available(True)
    widget.set_state(SequencerState(SequencerMode.CHASE, True, 500, 1))
    widget.show()
    try:
        widget.set_timing(LedTiming(1, True, 1, 1000))
        assert widget.timer.isActive()
        assert widget.timer.timerType() == Qt.TimerType.PreciseTimer
        deadline = widget._next_frame_at
        now[0] = 0.2
        widget.set_timing(LedTiming(2, True, 2, 1200))
        assert widget._next_frame_at == deadline
        now[0] = 0.4
        assert widget.model.view_time_ms == pytest.approx(400)
        assert widget.model.snapshot().time_ms == 200
        assert not widget.grab().isNull()
        now[0] = 3
        widget.timer.stop()  # timeout has expired before its handler is called
        widget._animate()
        assert not widget.timer.isActive()
        widget.set_timing(LedTiming(4, True, 3, 1400))
        assert widget.timer.isActive()
        widget.hide()
        assert not widget.timer.isActive()
    finally:
        widget.close()
