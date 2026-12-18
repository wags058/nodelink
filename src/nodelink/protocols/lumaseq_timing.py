"""Versioned, firmware-reported LED transitions; board uptime is not host time."""

import struct
from dataclasses import dataclass

from nodelink.protocols.lumaseq import is_newer_revision

TIMING_UUID = "8e7b0004-6c3a-4d2f-9b51-2e8f0a6c4d90"
_TIMING_PACKET = struct.Struct("<BBBBIQ")


@dataclass(frozen=True)
class LedTiming:
    mask: int
    running: bool
    sequence: int
    uptime_ms: int

    @classmethod
    def from_bytes(cls, data):
        if len(data) != _TIMING_PACKET.size:
            raise ValueError("An LED timing packet must contain 16 bytes.")
        version, flags, mask, reserved, sequence, uptime_ms = _TIMING_PACKET.unpack(data)
        if version != 1:
            raise ValueError(f"Unsupported LED timing version: {version}.")
        if flags & ~1 or reserved != 0 or mask & ~0x0F:
            raise ValueError("Invalid LED timing flags, reserved byte, or mask.")
        if bool(flags & 1) != bool(mask):
            raise ValueError("LED timing running flag disagrees with its mask.")
        return cls(mask, bool(flags & 1), sequence, uptime_ms)

    def missing_since(self, previous):
        return ((self.sequence - previous.sequence) & 0xFFFFFFFF) - 1

    def __str__(self):
        return (
            f"LED mask: 0x{self.mask:02X} | "
            f"Running: {'yes' if self.running else 'no'} | "
            f"Board uptime: {self.uptime_ms} ms | Sequence: {self.sequence}"
        )


def newer_timing(new, old):
    if not is_newer_revision(new.sequence, old.sequence):
        return False
    if new.uptime_ms < old.uptime_ms:
        raise ValueError("Board uptime moved backwards; reconnect to reset the timing session.")
    return True


def diagnose_timing(new, old):
    if old is None:
        return ()
    missing = new.missing_since(old)
    if missing:
        return (
            f"Missing {missing} LED timing reports between sequences "
            f"{old.sequence} and {new.sequence}; the waveform leaves a gap.",
        )
    return ()
