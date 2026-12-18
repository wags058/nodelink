"""Board-originated monitor samples, with independent validity for each metric."""

import struct
from dataclasses import dataclass

from nodelink.protocols.lumaseq import is_newer_revision

SERVICE_UUID = "8e7b0010-6c3a-4d2f-9b51-2e8f0a6c4d90"
MONITOR_UUID = "8e7b0011-6c3a-4d2f-9b51-2e8f0a6c4d90"
_PACKET = struct.Struct("<BBhHbBIQ")
TELEMETRY_STALE_SECONDS = 3.5


@dataclass(frozen=True)
class BoardSample:
    temperature_c: float | None
    supply_v: float | None
    rssi_dbm: int | None
    sequence: int
    uptime_ms: int

    @classmethod
    def from_bytes(cls, data):
        if len(data) != _PACKET.size:
            raise ValueError("A board monitor packet must contain 20 bytes.")
        version, flags, temp, mv, rssi, reserved, seq, uptime = _PACKET.unpack(data)
        if version != 1:
            raise ValueError(f"Unsupported board monitor version: {version}.")
        if flags & ~7 or reserved:
            raise ValueError("Invalid board monitor flags or reserved byte.")
        for flag, value in ((1, temp), (2, mv), (4, rssi)):
            if not flags & flag and value != 0:
                raise ValueError("An unavailable monitor reading must be encoded as zero.")
        if flags & 1 and not -5000 <= temp <= 15000:
            raise ValueError("Board temperature is outside the telemetry range.")
        if flags & 2 and not 0 < mv <= 6000:
            raise ValueError("Board supply voltage is outside the telemetry range.")
        if flags & 4 and not -127 <= rssi <= 20:
            raise ValueError("Board RSSI is outside the telemetry range.")
        return cls(
            temp / 100 if flags & 1 else None,
            mv / 1000 if flags & 2 else None,
            rssi if flags & 4 else None,
            seq,
            uptime,
        )

    def __str__(self):
        temp = "--" if self.temperature_c is None else f"{self.temperature_c:.2f} C"
        voltage = "--" if self.supply_v is None else f"{self.supply_v:.3f} V"
        rssi = "--" if self.rssi_dbm is None else f"{self.rssi_dbm} dBm"
        return (
            f"Chip temperature: {temp} | MCU VDD: {voltage} | Board RX RSSI: {rssi} | "
            f"Board uptime: {self.uptime_ms} ms | Sequence: {self.sequence}"
        )


def newer_sample(new, old):
    if not is_newer_revision(new.sequence, old.sequence):
        return False
    if new.uptime_ms < old.uptime_ms:
        raise ValueError("Board uptime moved backwards; reconnect to reset the monitor session.")
    return True
