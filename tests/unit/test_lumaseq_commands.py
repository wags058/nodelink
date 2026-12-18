import struct

import pytest

from nodelink.protocols.lumaseq import (
    INTERVALS_MS,
    SequencerMode,
    encode_interval,
    encode_mode,
    encode_running,
)


@pytest.mark.parametrize("mode,value", [(SequencerMode.CHASE, 0), (SequencerMode.PAIRS, 1)])
def test_mode_packets(mode, value):
    assert encode_mode(mode) == bytes([1, value, 0])


@pytest.mark.parametrize("running,value", [(False, 0), (True, 1)])
def test_running_packets(running, value):
    assert encode_running(running) == bytes([2, value, 0])


@pytest.mark.parametrize("interval", INTERVALS_MS)
def test_interval_packets_are_little_endian(interval):
    assert encode_interval(interval) == struct.pack("<BH", 3, interval)


@pytest.mark.parametrize("mode", [0, 1, 99, True, None, "chase"])
def test_invalid_mode_types_are_rejected(mode):
    with pytest.raises(ValueError):
        encode_mode(mode)


@pytest.mark.parametrize("running", [0, 1, 2, None, "yes"])
def test_invalid_running_types_are_rejected(running):
    with pytest.raises(ValueError):
        encode_running(running)


@pytest.mark.parametrize("interval", [0, 99, 150, 1001, 65536, 100.0, True, None, "100"])
def test_invalid_intervals_are_rejected(interval):
    with pytest.raises(ValueError):
        encode_interval(interval)
