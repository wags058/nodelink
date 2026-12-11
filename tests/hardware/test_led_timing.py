"""Read-only timing checks for an explicitly selected physical board."""

import asyncio
import pytest
from nodelink.profiles.lumaseq_timing import PROFILE
from nodelink.protocols.lumaseq_timing import TIMING_UUID, LedTiming, newer_timing
from nodelink.transports.ble import BleTransport

pytestmark = pytest.mark.hardware


def test_led_timing_read_and_subscription_snapshot(request):
    address = request.config.getoption("--device")

    async def scenario():
        transport = BleTransport()
        devices = await transport.discover()
        device = next((item for item in devices
                       if item.address.casefold() == address.casefold()), None)
        assert device is not None, f"Selected board {address} was not discovered."
        connection = transport.create_connection(device, lambda: None)
        try:
            await connection.open()
            if TIMING_UUID not in connection.channels:
                pytest.skip("This board has legacy firmware without LED timing.")
            assert PROFILE.matches(connection)
            notifications = asyncio.Queue()
            await connection.subscribe(TIMING_UUID, notifications.put_nowait)
            notified = LedTiming.from_bytes(
                await asyncio.wait_for(notifications.get(), timeout=5)
            )
            snapshot = LedTiming.from_bytes(await connection.read(TIMING_UUID))
            if snapshot.sequence == notified.sequence:
                assert snapshot == notified
            else:
                assert newer_timing(snapshot, notified)
            assert snapshot.mask <= 15
        finally:
            await connection.close()

    asyncio.run(scenario())
