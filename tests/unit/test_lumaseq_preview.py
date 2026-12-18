import pytest

from nodelink.features._lumaseq_preview_model import PreviewClock, mask_at_step, pattern_steps
from nodelink.protocols.lumaseq import SequencerMode, SequencerState


@pytest.mark.parametrize(
    "mode,expected",
    [
        (SequencerMode.CHASE, (1, 2, 4, 8, 1, 2, 4, 8)),
        (SequencerMode.PAIRS, (5, 10, 5, 10, 5, 10, 5, 10)),
    ],
)
def test_preview_matches_led_order_and_wraps(mode, expected):
    assert tuple(mask_at_step(mode, step) for step in range(8)) == expected


def test_unknown_preview_mode_is_rejected():
    with pytest.raises(ValueError):
        pattern_steps(99)


def test_clock_advances_by_elapsed_time_independent_of_render_rate():
    now = [10.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 200, 1))
    now[0] += 0.5
    assert clock.elapsed_ms == pytest.approx(500)
    assert clock.current_mask == 4
    now[0] += 10
    assert clock.elapsed_ms == pytest.approx(10500)
    assert clock.current_mask == 1


def test_stop_freezes_time_and_turns_all_preview_indicators_off():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.PAIRS, True, 500, 1))
    now[0] = 0.75
    assert clock.current_mask == 10
    clock.observe(SequencerState(SequencerMode.PAIRS, False, 500, 2))
    now[0] = 99
    assert clock.elapsed_ms == pytest.approx(750)
    assert clock.current_mask == 0
    clock.observe(SequencerState(SequencerMode.PAIRS, True, 500, 3))
    assert clock.elapsed_ms == 0
    assert clock.current_mask == 5


@pytest.mark.parametrize(
    "mode,interval",
    [
        (SequencerMode.PAIRS, 200),
        (SequencerMode.CHASE, 1000),
    ],
)
def test_new_pattern_or_interval_reanchors_local_preview(mode, interval):
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 200, 1))
    now[0] = 1
    clock.observe(SequencerState(mode, True, interval, 2))
    assert clock.elapsed_ms == 0
    assert clock.current_mask == mask_at_step(mode, 0)


def test_duplicate_settings_do_not_restart_preview_and_clear_resets_it():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    state = SequencerState(SequencerMode.CHASE, True, 500, 1)
    clock.observe(state)
    now[0] = 0.75
    clock.observe(state)
    assert clock.elapsed_ms == 750
    assert clock.current_mask == 2
    clock.clear()
    now[0] = 100
    assert clock.state is None
    assert clock.current_mask == 0
    assert clock.elapsed_ms == 0


def test_history_begins_empty_and_contains_only_elapsed_segments():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    assert clock.snapshot().segments == ()
    clock.observe(SequencerState(SequencerMode.CHASE, True, 500, 1))
    assert clock.snapshot().segments == ()
    now[0] = 0.25
    assert clock.snapshot().segments == ((0, 250, 1),)
    now[0] = 0.75
    frame = clock.snapshot()
    assert frame.segments == ((0, 500, 1), (500, 750, 2))
    assert all(end <= frame.time_ms for start, end, mask in frame.segments)


def test_mode_and_speed_changes_preserve_old_samples_without_rescaling():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 500, 1))
    now[0] = 1.25
    before = clock.snapshot()
    assert before.segments == ((0, 500, 1), (500, 1000, 2), (1000, 1250, 4))
    clock.observe(SequencerState(SequencerMode.PAIRS, True, 200, 2))
    assert clock.snapshot().time_ms == 1250
    assert clock.snapshot().segments == before.segments
    now[0] = 1.75
    frame = clock.snapshot()
    assert frame.segments[:3] == before.segments
    assert frame.segments[3:] == ((1250, 1450, 5), (1450, 1650, 10), (1650, 1750, 5))
    clock.observe(SequencerState(SequencerMode.PAIRS, True, 1000, 3))
    assert clock.snapshot().segments == frame.segments
    assert [marker.time_ms for marker in clock.snapshot().markers] == [1250, 1750]


def test_old_pattern_scrolls_out_of_fixed_window():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 500, 1))
    now[0] = 2
    clock.observe(SequencerState(SequencerMode.PAIRS, True, 1000, 2))
    now[0] = 11
    frame = clock.snapshot()
    assert frame.time_ms == 11000
    assert frame.segments[0][0] == 3000
    assert all(mask in (5, 10) for start, end, mask in frame.segments)
    assert frame.markers == ()


def test_left_edge_retains_the_level_of_a_partially_visible_segment():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 1000, 1))
    for time in (3, 6, 8.25):
        now[0] = time
        clock.snapshot()
    frame = clock.snapshot()
    assert frame.segments[0] == (250, 1000, 1)
    assert frame.transitions[0].time_ms == 0


def test_stop_holds_history_and_resume_keeps_it():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 500, 1))
    now[0] = 0.75
    clock.observe(SequencerState(SequencerMode.CHASE, False, 500, 2))
    held = clock.snapshot()
    now[0] = 20
    assert clock.snapshot().segments == held.segments
    assert clock.snapshot().time_ms == 750
    clock.observe(SequencerState(SequencerMode.CHASE, True, 500, 3))
    now[0] = 20.25
    assert clock.snapshot().segments == ((0, 500, 1), (500, 750, 2), (750, 1000, 1))


def test_long_hidden_gap_rebuilds_only_bounded_recent_history():
    now = [0.0]
    clock = PreviewClock(lambda: now[0])
    clock.observe(SequencerState(SequencerMode.CHASE, True, 100, 1))
    now[0] = 36000
    frame = clock.snapshot()
    assert len(frame.transitions) <= 82
    assert frame.segments[0][0] == frame.time_ms - 8000
    assert frame.segments[-1][1] == frame.time_ms
    clock.clear()
    assert clock.snapshot().transitions == ()
    assert clock.snapshot().segments == ()
