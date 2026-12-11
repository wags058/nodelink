"""Bounded board-timestamp history; never generate unreported LED edges."""

from collections import deque
from time import monotonic

from nodelink.features._lumaseq_preview_model import (
    HISTORY_WINDOW_MS, PreviewFrame, SettingsMarker, Transition,
)
from nodelink.protocols.lumaseq_timing import newer_timing


class ReportedClock:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self.clear()

    def clear(self):
        self.state = None
        self.sample = None
        self.missing_reports = 0
        self._origin = 0
        self._received_at = self._clock()
        self._time = 0.0
        self._transitions = deque(maxlen=512)
        self._markers = deque(maxlen=32)

    def observe(self, state):
        # Settings remain available for labels; they never create timing samples.
        self.state = state

    @property
    def stale(self):
        if self.sample is None or not self.sample.running:
            return False
        interval = self.state.interval_ms if self.state is not None else 1000
        return self._clock() - self._received_at > max(1.5, interval * 3 / 1000)

    @property
    def current_mask(self):
        return self.sample.mask if self.sample is not None and not self.stale else None

    @property
    def elapsed_ms(self):
        return self._time

    def _append(self, time_ms, mask):
        if self._transitions and self._transitions[-1].time_ms == time_ms:
            self._transitions.pop()
        self._transitions.append(Transition(time_ms, mask))

    def observe_timing(self, sample):
        previous = self.sample
        if previous is not None and not newer_timing(sample, previous):
            return False
        if previous is None:
            self._origin = sample.uptime_ms
        elif sample.missing_since(previous):
            missing = sample.missing_since(previous)
            self.missing_reports += missing
            # The exact position of any missing edge is unknown.
            self._append(self._time, None)
            self._markers.append(SettingsMarker(
                float(sample.uptime_ms - self._origin), f"{missing} reports missing",
            ))
        self._time = float(sample.uptime_ms - self._origin)
        self.sample = sample
        self._received_at = self._clock()
        self._append(self._time, sample.mask)
        cutoff = self._time - HISTORY_WINDOW_MS
        while len(self._transitions) > 1 and self._transitions[1].time_ms <= cutoff:
            self._transitions.popleft()
        while self._markers and self._markers[0].time_ms < cutoff:
            self._markers.popleft()
        return True

    def snapshot(self):
        return PreviewFrame(
            self._time, self._time, self.state, self.current_mask,
            tuple(self._transitions), tuple(self._markers),
        )
