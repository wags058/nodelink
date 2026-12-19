"""Verify live state notifications, rejected commands, and reconnects."""

import asyncio

import pytest
from bleak.exc import BleakError

from nodelink.profiles.lumaseq import PROFILE
from nodelink.protocols.lumaseq import COMMAND_UUID, STATE_UUID, encode_interval
from nodelink.transports.ble import BleTransport
from tests.hardware._ble_loop import run_ble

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
            interval = initial.interval_ms + 100 if initial.interval_ms < 1000 else 900
            expected = (initial.mode, initial.running, interval)
            try:
                # A bonded peer may already have notifications enabled. Exercise
                # an actual state change instead of requiring a new CCC snapshot.
                await connection.write(COMMAND_UUID, encode_interval(interval))
                async with asyncio.timeout(5):
                    while True:
                        notified = PROFILE.decode(await notifications.get())
                        if notified.fields == expected:
                            break
                assert PROFILE.decode(await connection.read(STATE_UUID)).fields == expected
            finally:
                await connection.write(COMMAND_UUID, encode_interval(initial.interval_ms))
                async with asyncio.timeout(5):
                    while (
                        PROFILE.decode(await connection.read(STATE_UUID)).fields != initial.fields
                    ):
                        await asyncio.sleep(0.05)
            restored = PROFILE.decode(await connection.read(STATE_UUID))

            with pytest.raises(BleakError):
                await connection.write(COMMAND_UUID, b"\xff\x00\x00")
            assert connection.is_connected
            assert PROFILE.decode(await connection.read(STATE_UUID)) == restored
        finally:
            await connection.close()

        await asyncio.sleep(1)
        reconnected = transport.create_connection(device, lambda: None)
        try:
            await reconnected.open()
            assert PROFILE.decode(await reconnected.read(STATE_UUID)) == restored
        finally:
            await reconnected.close()

    run_ble(scenario())
