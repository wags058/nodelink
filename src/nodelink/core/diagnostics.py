"""Bounded per-device diagnostic history and portable CSV snapshots."""

import csv
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime

HISTORY_LIMIT = 1000
MESSAGE_LIMIT = 4096
CSV_FIELDS = ("timestamp_utc", "device_id", "event", "profile", "details")


@dataclass(frozen=True)
class DiagnosticEvent:
    device_id: str
    kind: str
    message: str
    profile_id: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def timestamp_utc(self):
        return self.timestamp.astimezone(UTC).isoformat(timespec="milliseconds")


class DiagnosticHistory:
    """Owned by the GUI thread; survives feature-panel recreation and reconnects."""

    def __init__(self, limit=HISTORY_LIMIT):
        if limit < 1:
            raise ValueError("History limit must be positive.")
        self.limit = limit
        self._events = {}

    def append(self, event):
        history = self._events.get(event.device_id)
        if history is None:
            history = self._events[event.device_id] = deque(maxlen=self.limit)
        history.append(event)

    def snapshot(self, device_id):
        return tuple(self._events.get(device_id, ()))

    def clear(self, device_id):
        self._events.pop(device_id, None)


def export_csv(path, events):
    """Export exactly the supplied snapshot with standard CSV escaping."""
    with open(path, "w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(CSV_FIELDS)
        for event in events:
            writer.writerow(
                (
                    event.timestamp_utc,
                    event.device_id,
                    event.kind,
                    event.profile_id,
                    event.message,
                )
            )
