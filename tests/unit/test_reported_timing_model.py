import pytest

from nodelink.features._lumaseq_reported_model import ReportedClock
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.protocols.lumaseq_timing import LedTiming


def settings(running=True, interval=200):
    return SequencerState(SequencerMode.CHASE, running, interval, 1)


def test_edges_use_board_time_despite_delayed_host_arrival_and_never_extrapolate():
    now = [0.0]
    model = ReportedClock(lambda: now[0])
    model.observe(settings())
    assert model.current_mask is None
    assert model.snapshot().segments == ()
    model.observe_timing(LedTiming(1, True, 1, 2**50))
    now[0] = 10.0
    assert model.snapshot().segments == ()
    assert model.stale
    assert model.current_mask is None
    model.observe_timing(LedTiming(2, True, 2, 2**50 + 300))
    assert model.snapshot().segments == ((0, 300, 1),)
    assert model.snapshot().time_ms == 300
    now[0] = 11.0
    assert model.snapshot().time_ms == 300
    assert model.snapshot().segments == ((0, 300, 1),)
    assert model.current_mask == 2


def test_lost_reports_leave_unknown_gap_and_later_reports_resume_trace():
    model = ReportedClock(lambda: 0.0)
    model.observe(settings())
    model.observe_timing(LedTiming(1, True, 1, 1000))
    model.observe_timing(LedTiming(2, True, 2, 1200))
    model.observe_timing(LedTiming(8, True, 5, 1800))
    model.observe_timing(LedTiming(1, True, 6, 2000))
    assert model.missing_reports == 2
    assert model.snapshot().segments == ((0, 200, 1), (800, 1000, 8))
    assert model.snapshot().markers[0].label == "2 reports missing"


def test_settings_do_not_create_edges_and_stop_resume_preserves_board_elapsed_time():
    model = ReportedClock(lambda: 0.0)
    model.observe(settings())
    model.observe_timing(LedTiming(1, True, 1, 1000))
    model.observe_timing(LedTiming(2, True, 2, 1200))
    old = model.snapshot()
    model.observe(settings(False, 500))
    assert model.snapshot().transitions == old.transitions
    assert model.current_mask == 2
    model.observe_timing(LedTiming(0, False, 3, 1300))
    assert model.current_mask == 0
    model.observe_timing(LedTiming(4, True, 4, 20000))
    assert model.snapshot().time_ms == 19000
    assert model.snapshot().segments == ((11000, 19000, 0),)
    assert model.missing_reports == 0


def test_duplicate_and_old_packets_are_ignored_and_new_sessions_reset_ordering():
    model = ReportedClock(lambda: 0.0)
    sample = LedTiming(1, True, 20, 2000)
    model.observe_timing(sample)
    assert not model.observe_timing(sample)
    assert not model.observe_timing(LedTiming(2, True, 19, 1900))
    with pytest.raises(ValueError):
        model.observe_timing(LedTiming(4, True, 21, 10))
    assert model.sample == sample
    model.clear()
    assert model.sample is None
    assert model.observe_timing(LedTiming(2, True, 1, 10))
    assert model.missing_reports == 0
    assert model.current_mask == 2


def test_history_is_bounded_and_device_clocks_remain_independent():
    a, b = ReportedClock(lambda: 0.0), ReportedClock(lambda: 0.0)
    for sequence in range(5000):
        a.observe_timing(LedTiming(1 << (sequence % 4), True, sequence, sequence * 100))
    b.observe_timing(LedTiming(10, True, 200, 2**48))
    frame = a.snapshot()
    assert len(frame.transitions) <= 82
    assert all(end >= frame.time_ms - 8000 for start, end, mask in frame.segments)
    assert a.current_mask == 8
    assert b.snapshot().time_ms == 0
    assert b.current_mask == 10


def test_viewport_advances_between_reports_without_fabricating_led_history():
    now = [0.0]
    model = ReportedClock(lambda: now[0])
    model.observe(settings(interval=500))
    model.observe_timing(LedTiming(1, True, 1, 1000))
    now[0] = 0.5
    model.observe_timing(LedTiming(2, True, 2, 1500))
    frame = model.snapshot()
    now[0] = 0.75
    assert model.view_time_ms == pytest.approx(750)
    assert model.snapshot() == frame
    assert model.sample.sequence == 2
    assert model.snapshot().segments == ((0, 500, 1),)


def test_late_reports_do_not_move_the_viewport_backwards_and_stop_freezes_it():
    now = [0.0]
    model = ReportedClock(lambda: now[0])
    model.observe(settings(interval=500))
    model.observe_timing(LedTiming(1, True, 1, 1000))
    now[0] = 0.7
    before = model.view_time_ms
    model.observe_timing(LedTiming(2, True, 2, 1500))
    assert model.view_time_ms == before
    assert model.snapshot().time_ms == 500
    now[0] = 0.9
    assert model.view_time_ms == pytest.approx(900)
    model.observe_timing(LedTiming(0, False, 3, 1800))
    frozen = model.view_time_ms
    now[0] = 20
    assert model.view_time_ms == frozen
    assert model.snapshot().time_ms == 800


def test_viewport_caps_at_staleness_and_clear_resets_both_clocks():
    now = [0.0]
    model = ReportedClock(lambda: now[0])
    model.observe(settings(interval=500))
    model.observe_timing(LedTiming(1, True, 1, 1000))
    now[0] = 2
    assert model.stale
    assert model.view_time_ms == 1500
    now[0] = 20
    assert model.view_time_ms == 1500
    assert model.snapshot().segments == ()
    model.clear()
    assert model.view_time_ms == 0
    assert model.snapshot().time_ms == 0


def test_interval_changes_do_not_rewind_the_view_or_create_reports():
    now = [0.0]
    model = ReportedClock(lambda: now[0])
    model.observe(settings(interval=1000))
    model.observe_timing(LedTiming(1, True, 1, 1000))
    now[0] = 2
    before = model.view_time_ms
    frame = model.snapshot()
    model.observe(settings(interval=100))
    assert model.view_time_ms >= before
    assert model.snapshot().transitions == frame.transitions
    assert model.sample.sequence == 1
