"""Opt-in board inference regression, using saved envelopes rather than a desktop model."""

import asyncio
import json
import zlib
from pathlib import Path

import pytest
from bleak import BleakClient

from nodelink.protocols.morse_receive import COMMAND_UUID, STATE_UUID, ReceiveResult, packets
from tests.hardware._ble_loop import run_ble

pytestmark = pytest.mark.hardware


def test_board_returns_portable_model_predictions(request):
    address = request.config.getoption("--device")
    vectors = json.loads(
        (Path(__file__).parents[1] / "fixtures/morse_receive_board.json").read_text()
    )

    async def run():
        async with BleakClient(address, winrt={"use_cached_services": False}) as client:
            results = asyncio.Queue()
            await client.start_notify(
                STATE_UUID,
                lambda _, data: results.put_nowait(ReceiveResult.from_bytes(bytes(data))),
            )
            await client.write_gatt_char(COMMAND_UUID, b"\x04\x00\x00", response=True)
            times = []
            for sequence, vector in enumerate(vectors, 1):
                data = bytes(vector["samples"])
                for payload in packets(sequence, data):
                    await client.write_gatt_char(COMMAND_UUID, payload, response=True)
                reply = await asyncio.wait_for(results.get(), 15)
                assert reply.sequence == sequence
                assert reply.checksum == zlib.crc32(data)
                assert reply.model == 1
                assert reply.character == vector["expected"]
                times.append(reply.milliseconds)
            print(f"\n{len(times)} board predictions matched; latency {min(times)}–{max(times)} ms")

    run_ble(run())
