import struct

import pytest

from nodelink.protocols.lumaseq import (
    SequencerMode,
    SequencerState,
    is_newer_revision,
)


@pytest.mark.parametrize(
    "mode,running,interval,revision",
    [(0, 1, 500, 0x12345678), (1, 0, 1000, 0xFFFFFFFF)],
)
def test_decode_state(mode, running, interval, revision):
    packet = struct.pack("<BBHI", mode, running, interval, revision)
    state = SequencerState.from_bytes(packet)

    assert state.mode == SequencerMode(mode)
    assert state.running is bool(running)
    assert state.interval_ms == interval
    assert state.revision == revision


@pytest.mark.parametrize("length", [0, 7, 9])
def test_reject_invalid_length(length):
    with pytest.raises(ValueError):
        SequencerState.from_bytes(bytes(length))


@pytest.mark.parametrize(
    "mode,running,interval",
    [(2, 0, 500), (0, 2, 500), (0, 0, 99), (0, 0, 150), (0, 0, 1001)],
)
def test_reject_invalid_fields(mode, running, interval):
    packet = struct.pack("<BBHI", mode, running, interval, 0)

    with pytest.raises(ValueError):
        SequencerState.from_bytes(packet)


@pytest.mark.parametrize(
    "new,current,expected",
    [
        (1, 0, True),
        (1, 1, False),
        (0, 1, False),
        (0, 0xFFFFFFFF, True),
        (0xFFFFFFFF, 0, False),
        (0x80000000, 0, False),
    ],
)
def test_revision_ordering(new, current, expected):
    assert is_newer_revision(new, current) is expected
