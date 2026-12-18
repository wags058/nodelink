"""Bounded rolling history of locally estimated LED transitions."""

from collections import deque
from dataclasses import dataclass
from time import monotonic

from nodelink.protocols.lumaseq import SequencerMode

HISTORY_WINDOW_MS = 8000.0


def pattern_steps(mode):
    if mode == SequencerMode.CHASE:
        return (0x01, 0x02, 0x04, 0x08)
    if mode == SequencerMode.PAIRS:
        return (0x05, 0x0A)
    raise ValueError("Unknown preview mode.")


def mask_at_step(mode, step):
    steps = pattern_steps(mode)
    return steps[step % len(steps)]


@dataclass(frozen=True)
class Transition:
    time_ms: float
    mask: int | None


@dataclass(frozen=True)
class SettingsMarker:
    time_ms: float
    label: str


@dataclass(frozen=True)
class PreviewFrame:
    time_ms: float
    elapsed_ms: float
    state: object
    mask: int | None
    transitions: tuple
    markers: tuple

    @property
    def segments(self):
        """Only elapsed history; never draw future pattern samples."""
        result = []
        cutoff = self.time_ms - HISTORY_WINDOW_MS
        for index, point in enumerate(self.transitions):
            end = (
                self.transitions[index + 1].time_ms
                if index + 1 < len(self.transitions)
                else self.time_ms
            )
            end = min(end, self.time_ms)
            start = max(point.time_ms, cutoff)
            if end > start and point.mask is not None:
                result.append((start, end, point.mask))
        return tuple(result)


class PreviewClock:
    """Record exact estimated edges, independent of the GUI repaint rate."""

    def __init__(self, clock=monotonic):
        self._clock = clock
        self.state = None
        self._elapsed = 0.0
        self._time = 0.0
        self._anchor = clock()
        self._transitions = deque(maxlen=512)
        self._markers = deque(maxlen=32)

    def clear(self):
        self.state = None
        self._elapsed = self._time = 0.0
        self._anchor = self._clock()
        self._transitions.clear()
        self._markers.clear()

    @staticmethod
    def _step(elapsed, interval):
        return int((elapsed + 1e-7) // interval)

    def _append(self, time_ms, mask):
        if self._transitions and abs(self._transitions[-1].time_ms - time_ms) < 1e-7:
            self._transitions.pop()
        if not self._transitions or self._transitions[-1].mask != mask:
            self._transitions.append(Transition(time_ms, mask))

    def _trim(self):
        cutoff = self._time - HISTORY_WINDOW_MS
        # Keep one predecessor so a level crossing the left edge remains defined.
        while len(self._transitions) > 1 and self._transitions[1].time_ms <= cutoff:
            self._transitions.popleft()
        while self._markers and self._markers[0].time_ms < cutoff:
            self._markers.popleft()

    def _advance(self):
        now = self._clock()
        delta = max(0.0, now - self._anchor) * 1000.0
        self._anchor = now
        if self.state is None or not self.state.running:
            return

        interval = self.state.interval_ms
        end_time = self._time + delta
        end_elapsed = self._elapsed + delta
        phase_origin = self._time - self._elapsed
        first_step = self._step(self._elapsed, interval) + 1
        cutoff = end_time - HISTORY_WINDOW_MS
        if cutoff > self._time:
            # A long-hidden tab only needs the most recent window, not every
            # transition since it was last painted.
            self._transitions.clear()
            cutoff_step = self._step(cutoff - phase_origin, interval)
            self._append(cutoff, mask_at_step(self.state.mode, cutoff_step))
            first_step = cutoff_step + 1
        last_step = self._step(end_elapsed, interval)
        for step in range(first_step, last_step + 1):
            self._append(phase_origin + step * interval, mask_at_step(self.state.mode, step))
        self._time = end_time
        self._elapsed = end_elapsed
        self._trim()

    @property
    def elapsed_ms(self):
        self._advance()
        return self._elapsed

    @property
    def current_mask(self):
        self._advance()
        return self._mask()

    def _mask(self):
        if self.state is None or not self.state.running:
            return 0
        return mask_at_step(self.state.mode, self._step(self._elapsed, self.state.interval_ms))

    def snapshot(self):
        self._advance()
        return PreviewFrame(
            self._time,
            self._elapsed,
            self.state,
            self._mask(),
            tuple(self._transitions),
            tuple(self._markers),
        )

    def observe(self, state):
        self._advance()
        old = self.state
        timing_changed = old is not None and (
            old.mode != state.mode or old.interval_ms != state.interval_ms
        )
        starting = state.running and (old is None or not old.running)
        if old is None or timing_changed or starting:
            self._elapsed = 0.0
        self.state = state
        self._append(self._time, self._mask())
        if timing_changed or (old is not None and starting):
            mode = "Chase" if state.mode == SequencerMode.CHASE else "Pairs"
            marker = SettingsMarker(self._time, f"{mode} / {state.interval_ms} ms")
            if self._markers and self._markers[-1].time_ms == marker.time_ms:
                self._markers.pop()
            self._markers.append(marker)
        self._trim()
