import asyncio

import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionStatus
from nodelink.core.hub import DeviceHub
from nodelink.protocols.lumaseq_timing import TIMING_UUID
from tests.fakes import Recording, wait_until
from tests.timing_fakes import TimingTransport, timing_packet


def test_timing_reports_and_missing_warnings_stay_with_the_correct_board():
    async def scenario():
        transport, recording = TimingTransport(), Recording()
        hub = DeviceHub({"fake": transport}, load_extensions()[1], recording.events())
        try:
            await hub.scan()
            for device in transport.devices:
                await hub.connect(device.id)
            await wait_until(lambda: len(recording.states) == 4)
            assert "lumaseq.timing" in hub.sessions["fake:a"].capabilities
            # Subscribe and read give the same initial sample; retain it once.
            assert len([s for s in recording.states if s[1] == "lumaseq.timing"]) == 2
            a = transport.connections["fake:a"]
            a.emit_timing(4, 1600, 8)
            warnings = [event for event in recording.diagnostics if event.kind == "Warning"]
            assert len(warnings) == 1
            assert warnings[0].device_id == "fake:a"
            assert "Missing 2" in warnings[0].message
            before = len(recording.states)
            a.emit_timing(3, 1400, 4)
            assert len(recording.states) == before
            a.notifications[TIMING_UUID](b"bad")
            a.emit_timing(5, 1800, 1)
            await hub.send_command("fake:a", "lumaseq", bytes([2, 0, 0]))
            assert hub.sessions["fake:a"].status == SessionStatus.CONNECTED
            assert transport.connections["fake:a"].writes
            errors = [event for event in recording.diagnostics if event.kind == "Error"]
            assert len(errors) == 1
            assert errors[0].profile_id == "lumaseq.timing"
            # A read-after-subscribe snapshot must not roll back a newer notification.
            assert recording.states[-1][2].sequence == 5
        finally:
            await hub.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("fault", ["bad_timing", "fail_timing_subscribe", "fail_timing_read"])
def test_optional_timing_failure_does_not_disconnect_controls(fault):
    async def scenario():
        transport, recording = TimingTransport(), Recording()
        setattr(transport, fault, True)
        hub = DeviceHub({"fake": transport}, load_extensions()[1], recording.events())
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: any(event.kind == "Error" for event in recording.diagnostics))
            assert hub.sessions["fake:a"].status == SessionStatus.CONNECTED
            await hub.send_command("fake:a", "lumaseq", bytes([2, 0, 0]))
            assert len(transport.connections["fake:a"].writes) == 1
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_reconnect_accepts_reset_board_timestamp_and_sequence():
    async def scenario():
        transport, recording = TimingTransport(), Recording()
        hub = DeviceHub({"fake": transport}, load_extensions()[1], recording.events())
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 2)
            transport.connections["fake:a"].emit_timing(100, 2**40, 4)
            await hub.disconnect("fake:a")
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 5)
            assert recording.states[-1][2].sequence == 1
            assert recording.states[-1][2].uptime_ms == 1000
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_older_read_cannot_replace_a_newer_notification():
    async def scenario():
        transport, recording = TimingTransport(), Recording()
        create = transport.create_connection

        def create_with_stale_read(device, callback):
            connection = create(device, callback)
            read = connection.read

            async def stale_read(channel):
                if channel == TIMING_UUID:
                    connection.emit_timing(3, 1400, 4)
                    return timing_packet(2, 1200, 2)
                return await read(channel)

            connection.read = stale_read
            return connection

        transport.create_connection = create_with_stale_read
        hub = DeviceHub({"fake": transport}, load_extensions()[1], recording.events())
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 3)
            assert recording.states[-1][2].sequence == 3
            assert not any(
                getattr(state, "sequence", None) == 2 for device, profile, state in recording.states
            )
        finally:
            await hub.close()

    asyncio.run(scenario())
