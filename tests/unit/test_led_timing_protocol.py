import struct

import pytest

from nodelink.protocols.lumaseq_timing import (
    LedTiming,
    diagnose_timing,
    newer_timing,
)
from tests.timing_fakes import timing_packet


@pytest.mark.parametrize("mask", [0, 1, 2, 4, 8, 5, 10, 15])
def test_packet_decoding_preserves_full_width_board_time_and_sequence(mask):
    sample = LedTiming.from_bytes(timing_packet(0xFFFFFFFF, 2**64 - 1, mask))
    assert sample.mask == mask
    assert sample.running == bool(mask)
    assert sample.sequence == 0xFFFFFFFF
    assert sample.uptime_ms == 2**64 - 1
    assert f"0x{mask:02X}" in str(sample)
    assert "Board uptime" in str(sample)


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"bad",
        bytes(15),
        bytes(17),
        struct.pack("<BBBBIQ", 2, 1, 1, 0, 0, 0),
        struct.pack("<BBBBIQ", 1, 2, 1, 0, 0, 0),
        struct.pack("<BBBBIQ", 1, 1, 16, 0, 0, 0),
        struct.pack("<BBBBIQ", 1, 1, 1, 1, 0, 0),
        struct.pack("<BBBBIQ", 1, 0, 1, 0, 0, 0),
        struct.pack("<BBBBIQ", 1, 1, 0, 0, 0, 0),
    ],
)
def test_malformed_or_unknown_packets_are_rejected(payload):
    with pytest.raises(ValueError):
        LedTiming.from_bytes(payload)


def test_ordering_rollover_missing_reports_and_clock_reset():
    old = LedTiming(1, True, 0xFFFFFFFF, 1000)
    new = LedTiming(2, True, 0, 1100)
    assert newer_timing(new, old)
    assert new.missing_since(old) == 0
    assert diagnose_timing(new, old) == ()
    assert not newer_timing(old, new)
    assert not newer_timing(new, new)
    skipped = LedTiming(4, True, 3, 1500)
    assert skipped.missing_since(new) == 2
    assert "Missing 2" in diagnose_timing(skipped, new)[0]
    assert diagnose_timing(skipped, None) == ()
    with pytest.raises(ValueError, match="uptime moved backwards"):
        newer_timing(LedTiming(8, True, 4, 10), skipped)
