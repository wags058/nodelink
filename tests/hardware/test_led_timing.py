"""Verify reported LED transitions across bonded reconnects."""

import asyncio

import pytest

from nodelink.profiles.lumaseq_timing import PROFILE
from nodelink.protocols.lumaseq import COMMAND_UUID, STATE_UUID, SequencerState, encode_running
from nodelink.protocols.lumaseq_timing import TIMING_UUID, LedTiming, newer_timing
from nodelink.transports.ble import BleTransport
from tests.hardware._ble_loop import run_ble

pytestmark = pytest.mark.hardware


def test_led_timing_read_and_subscription_snapshot(request):
    address = request.config.getoption("--device")

    async def scenario():
        transport = BleTransport()
        devices = await transport.discover()
        device = next(
            (item for item in devices if item.address.casefold() == address.casefold()), None
        )
        assert device is not None, f"Selected board {address} was not discovered."
        for attempt in range(2):
            connection = transport.create_connection(device, lambda: None)
            try:
                await connection.open()
                if TIMING_UUID not in connection.channels:
                    pytest.skip("This board has legacy firmware without LED timing.")
                assert PROFILE.matches(connection)
                original = SequencerState.from_bytes(await connection.read(STATE_UUID))
                anchor = LedTiming.from_bytes(await connection.read(TIMING_UUID))
                notifications = asyncio.Queue()
                await connection.subscribe(TIMING_UUID, notifications.put_nowait)
                try:
                    # A restored subscription may send its snapshot before the
                    # new client attaches. Check a real edge on each connection.
                    await connection.write(COMMAND_UUID, encode_running(not original.running))
                    async with asyncio.timeout(5):
                        while True:
                            notified = LedTiming.from_bytes(await notifications.get())
                            if (
                                newer_timing(notified, anchor)
                                and notified.running != original.running
                            ):
                                break
                    snapshot = LedTiming.from_bytes(await connection.read(TIMING_UUID))
                    if snapshot.sequence == notified.sequence:
                        assert snapshot == notified
                    else:
                        assert newer_timing(snapshot, notified)
                    assert snapshot.mask <= 15
                finally:
                    await connection.write(COMMAND_UUID, encode_running(original.running))
                    async with asyncio.timeout(5):
                        while (
                            SequencerState.from_bytes(await connection.read(STATE_UUID)).fields
                            != original.fields
                        ):
                            await asyncio.sleep(0.05)
            finally:
                await connection.close()
            if attempt == 0:
                await asyncio.sleep(1)

    run_ble(scenario())
