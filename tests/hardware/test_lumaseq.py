"""Read-only compatibility checks for one explicitly selected physical board."""

import asyncio

import pytest
from bleak.exc import BleakError

from nodelink.profiles.lumaseq import PROFILE
from nodelink.protocols.lumaseq import COMMAND_UUID, STATE_UUID
from nodelink.transports.ble import BleTransport

pytestmark = pytest.mark.hardware


def test_lumaseq_reads_notifications_rejection_and_reconnect(request):
    address = request.config.getoption("--device")

    async def scenario():
        transport = BleTransport()
        devices = await transport.discover()
        device = next(
            (item for item in devices if item.address.casefold() == address.casefold()),
            None,
        )
        if device is None:
            raise AssertionError(f"Selected board {address} was not discovered.")

        connection = transport.create_connection(device, lambda: None)
        try:
            await connection.open()
            assert PROFILE.matches(connection), "Board does not expose the LumaSeq profile."
            initial = PROFILE.decode(await connection.read(STATE_UUID))
            notifications = asyncio.Queue()
            await connection.subscribe(STATE_UUID, notifications.put_nowait)
            notification = PROFILE.decode(
                await asyncio.wait_for(notifications.get(), timeout=5)
            )
            assert notification == initial

            with pytest.raises(BleakError):
                await connection.write(COMMAND_UUID, b"\xff\x00\x00")
            assert connection.is_connected
            assert PROFILE.decode(await connection.read(STATE_UUID)) == initial
        finally:
            await connection.close()

        await asyncio.sleep(1)
        reconnected = transport.create_connection(device, lambda: None)
        try:
            await reconnected.open()
            assert PROFILE.decode(await reconnected.read(STATE_UUID)) == initial
        finally:
            await reconnected.close()

    asyncio.run(scenario())
