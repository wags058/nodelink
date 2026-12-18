import pytest

from nodelink.profiles.board_monitor import PROFILE
from nodelink.protocols.board_monitor import BoardSample, newer_sample
from tests.fakes import FakeTransport
from tests.monitor_fakes import MonitorTransport, monitor_packet


def test_firmware_golden_packet_signed_units_and_64_bit_uptime():
    sample = BoardSample.from_bytes(bytes.fromhex("010783ff0807bd00040302010807060504030201"))
    assert sample == BoardSample(-1.25, 1.8, -67, 0x01020304, 0x0102030405060708)


@pytest.mark.parametrize(
    "flags,temp,mv,rssi,expected",
    [
        (0, 0, 0, 0, (None, None, None)),
        (1, 0, 0, 0, (0.0, None, None)),
        (2, 0, 1800, 0, (None, 1.8, None)),
        (4, 0, 0, -90, (None, None, -90)),
        (7, -5000, 6000, 20, (-50.0, 6.0, 20)),
    ],
)
def test_independent_metric_validity(flags, temp, mv, rssi, expected):
    sample = BoardSample.from_bytes(monitor_packet(flags=flags, temp=temp, mv=mv, rssi=rssi))
    assert (sample.temperature_c, sample.supply_v, sample.rssi_dbm) == expected


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 2},
        {"flags": 8},
        {"reserved": 1},
        {"flags": 0},
        {"temp": -5001},
        {"temp": 15001},
        {"mv": 0},
        {"mv": 6001},
        {"rssi": 127},
        {"rssi": -128},
    ],
)
def test_reject_malformed_or_out_of_range_samples(changes):
    with pytest.raises(ValueError):
        BoardSample.from_bytes(monitor_packet(**changes))


@pytest.mark.parametrize("packet", [b"", b"x" * 19, b"x" * 21])
def test_reject_invalid_lengths(packet):
    with pytest.raises(ValueError):
        BoardSample.from_bytes(packet)


def test_duplicates_old_samples_rollover_and_board_reset():
    old = BoardSample(25, 1.8, -50, 0xFFFFFFFF, 2000)
    assert newer_sample(BoardSample(26, 1.8, -50, 0, 3000), old)
    assert not newer_sample(old, old)
    assert not newer_sample(BoardSample(26, 1.8, -50, 0xFFFFFFFE, 3000), old)
    with pytest.raises(ValueError, match="uptime"):
        newer_sample(BoardSample(26, 1.8, -50, 0, 1000), old)


def test_profile_is_optional_and_requires_its_own_service():
    device = FakeTransport().devices[0]
    assert not PROFILE.matches(FakeTransport().create_connection(device, lambda: None))
    assert PROFILE.matches(MonitorTransport().create_connection(device, lambda: None))
    assert not PROFILE.fatal_state_errors
