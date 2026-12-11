"""LumaSeq BLE identifiers and state-packet decoding."""

from dataclasses import dataclass
from enum import IntEnum
import struct

SERVICE_UUID = "8e7b0001-6c3a-4d2f-9b51-2e8f0a6c4d90"
COMMAND_UUID = "8e7b0002-6c3a-4d2f-9b51-2e8f0a6c4d90"
STATE_UUID = "8e7b0003-6c3a-4d2f-9b51-2e8f0a6c4d90"
_STATE_PACKET = struct.Struct("<BBHI")


class SequencerMode(IntEnum):
    CHASE = 0
    PAIRS = 1


@dataclass(frozen=True)
class SequencerState:
    mode: SequencerMode
    running: bool
    interval_ms: int
    revision: int

    @classmethod
    def from_bytes(cls, data: bytes | bytearray) -> "SequencerState":
        if len(data) != _STATE_PACKET.size:
            raise ValueError("A LumaSeq state packet must contain 8 bytes.")

        mode, running, interval_ms, revision = _STATE_PACKET.unpack(data)

        if mode not in (0, 1):
            raise ValueError("Invalid sequencer mode.")
        if running not in (0, 1):
            raise ValueError("Invalid running flag.")
        if not 100 <= interval_ms <= 1000 or interval_ms % 100 != 0:
            raise ValueError("Invalid pattern interval.")

        return cls(SequencerMode(mode), bool(running), interval_ms, revision)

    @property
    def fields(self) -> tuple[SequencerMode, bool, int]:
        return self.mode, self.running, self.interval_ms

    def __str__(self) -> str:
        mode = "chase" if self.mode == SequencerMode.CHASE else "alternating pairs"
        return (
            f"Mode: {mode} | Running: {'yes' if self.running else 'no'}"
            f" | Interval: {self.interval_ms} ms | Revision: {self.revision}"
        )


def is_newer_revision(new: int, current: int) -> bool:
    """Compare uint32 revisions, including rollover from UINT32_MAX to zero."""
    difference = (new - current) & 0xFFFFFFFF
    return 0 < difference < 0x80000000
