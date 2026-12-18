import asyncio

import pytest

from nodelink.core.hub import DeviceHub
from nodelink.profiles.lumaseq import PROFILE
from tests.fakes import FakeTransport, Recording, wait_until

PACKETS = (bytes([1, 1, 0]), bytes([3, 244, 1]), bytes([2, 1, 0]))
STOP = bytes([2, 0, 0])


def test_batch_is_ordered_and_other_boards_are_not_blocked():
    async def scenario():
        transport = FakeTransport()
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        release = asyncio.Event()
        entered = asyncio.Event()
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await hub.connect("fake:b")
            await wait_until(lambda: len(recording.states) == 2)
            a = transport.connections["fake:a"]
            original_write = a.write

            async def delayed(channel, payload):
                if payload == PACKETS[0]:
                    entered.set()
                    await release.wait()
                await original_write(channel, payload)

            a.write = delayed
            batch = asyncio.create_task(hub.send_commands("fake:a", "lumaseq", PACKETS))
            await entered.wait()
            stop = asyncio.create_task(hub.send_command("fake:a", "lumaseq", STOP))
            await asyncio.sleep(0)
            await hub.send_command("fake:b", "lumaseq", STOP)
            assert a.writes == []
            assert transport.connections["fake:b"].writes[0][1] == STOP
            release.set()
            await asyncio.gather(batch, stop)
            assert [payload for channel, payload in a.writes] == [*PACKETS, STOP]
        finally:
            release.set()
            await hub.close()

    asyncio.run(scenario())


def test_failed_packet_aborts_remaining_batch():
    async def scenario():
        transport = FakeTransport()
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: recording.states)
            a = transport.connections["fake:a"]

            async def reject(channel, payload):
                a.writes.append((channel, payload))
                if payload == PACKETS[1]:
                    raise RuntimeError("Rejected interval")

            a.write = reject
            with pytest.raises(RuntimeError, match="Rejected interval"):
                await hub.send_commands("fake:a", "lumaseq", PACKETS)
            assert [payload for channel, payload in a.writes] == list(PACKETS[:2])
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_old_batch_cannot_continue_against_reconnected_session():
    async def scenario():
        transport = FakeTransport()
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        release = asyncio.Event()
        entered = asyncio.Event()
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: recording.states)
            old = transport.connections["fake:a"]

            async def delayed(channel, payload):
                entered.set()
                await release.wait()
                old.writes.append((channel, payload))

            old.write = delayed
            batch = asyncio.create_task(hub.send_commands("fake:a", "lumaseq", PACKETS))
            await entered.wait()
            stop = asyncio.create_task(hub.send_command("fake:a", "lumaseq", STOP))
            await asyncio.sleep(0)
            await hub.disconnect("fake:a")
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 2)
            new = transport.connections["fake:a"]
            release.set()
            for task in (batch, stop):
                with pytest.raises(RuntimeError, match="disconnected"):
                    await task
            assert len(old.writes) == 1
            assert new.writes == []
        finally:
            release.set()
            await hub.close()

    asyncio.run(scenario())
