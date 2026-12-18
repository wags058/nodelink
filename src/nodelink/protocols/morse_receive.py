"""64-sample envelope upload; only the board returns a decoded character."""

import struct
from dataclasses import dataclass

SERVICE_UUID = "8e7b0030-6c3a-4d2f-9b51-2e8f0a6c4d90"
COMMAND_UUID = "8e7b0031-6c3a-4d2f-9b51-2e8f0a6c4d90"
STATE_UUID = "8e7b0032-6c3a-4d2f-9b51-2e8f0a6c4d90"


@dataclass(frozen=True)
class ReceiveResult:
    status: int
    character: str
    confidence: int
    sequence: int
    model: int
    revision: int
    milliseconds: int
    checksum: int

    @classmethod
    def from_bytes(cls, payload):
        if len(payload) != 20:
            raise ValueError("Invalid receiver result length")
        version, status, char, confidence, seq, model, rev, ms, checksum = struct.unpack(
            "<BBBBHHIII", payload
        )
        if (
            version != 1
            or status not in (0, 1)
            or confidence > 100
            or (status == 1 and chr(char) not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        ):
            raise ValueError("Unsupported receiver result")
        return cls(status, chr(char) if char else "", confidence, seq, model, rev, ms, checksum)


def packets(sequence, values):
    if len(values) != 64:
        raise ValueError("Expected 64 envelope samples")
    data = bytes(values)
    return (
        [struct.pack("<BH", 1, sequence)]
        + [struct.pack("<BHB", 2, sequence, at) + data[at : at + 16] for at in range(0, 64, 16)]
        + [struct.pack("<BH", 3, sequence)]
    )
