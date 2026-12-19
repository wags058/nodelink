import asyncio

import pytest

from nodelink.core.contracts import SessionStatus
from nodelink.core.hub import DeviceHub
from nodelink.profiles.lumaseq import PROFILE
from nodelink.protocols.lumaseq import COMMAND_UUID
from tests.fakes import FakeTransport, Recording, wait_until


def make_hub(transport):
    recording = Recording()
    return DeviceHub({"fake": transport}, [PROFILE], recording.events()), recording


def test_multiple_boards_keep_state_and_commands_isolated():
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await hub.connect("fake:b")
            await wait_until(lambda: len(recording.states) == 2)

            current = {device: state for device, profile, state in recording.states}
            assert current["fake:a"].interval_ms == 200
            assert current["fake:b"].interval_ms == 500

            count = len(recording.states)
            transport.connections["fake:a"].emit(1, 0, 900, 9)
            assert len(recording.states) == count

            transport.connections["fake:b"].emit(1, 0, 600, 11)
            assert recording.states[-1][0] == "fake:b"
            assert recording.states[-1][2].interval_ms == 600

            await hub.send_command("fake:a", "lumaseq", b"\x02\x00\x00")
            assert transport.connections["fake:a"].writes == [(COMMAND_UUID, b"\x02\x00\x00")]
            assert transport.connections["fake:b"].writes == []

            await hub.disconnect("fake:a")
            assert transport.connections["fake:a"].closed
            assert hub.sessions["fake:b"].status == SessionStatus.CONNECTED
        finally:
            await hub.close()
        assert all(connection.closed for connection in transport.connections.values())

    asyncio.run(scenario())


def test_duplicate_connect_does_not_create_another_client():
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 1)
            assert transport.created == 1
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_cancel_during_connection_cleans_up():
    async def scenario():
        transport = FakeTransport()
        transport.gate = asyncio.Event()
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: "fake:a" in transport.connections)
            await hub.disconnect("fake:a")
            assert transport.connections["fake:a"].closed
            assert hub.sessions["fake:a"].status == SessionStatus.DISCONNECTED
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_client_construction_failure_does_not_strand_session():
    async def scenario():
        transport = FakeTransport()
        transport.fail_factory = True
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: hub.sessions["fake:a"].status == SessionStatus.FAILED)
            assert "Client construction failed" in recording.errors[-1]
            assert not hub._tasks
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_invalid_firmware_packet_reports_failure_and_disconnects():
    async def scenario():
        transport = FakeTransport()
        transport.bad_packet = True
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: hub.sessions["fake:a"].status == SessionStatus.FAILED)
            assert transport.connections["fake:a"].closed
            assert recording.errors
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_unrecognized_firmware_can_connect_without_lumaseq_profile():
    async def scenario():
        transport = FakeTransport()
        transport.generic = True
        hub, recording = make_hub(transport)
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: hub.sessions["fake:a"].status == SessionStatus.CONNECTED)
            assert hub.sessions["fake:a"].capabilities == frozenset()
            assert hub.sessions["fake:a"].profile_ids == ()
            assert recording.states == []
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_discovery_failure_clears_busy_state():
    async def scenario():
        transport = FakeTransport()
        transport.fail_scan = True
        hub, recording = make_hub(transport)
        await hub.scan()
        assert recording.scanning == [True, False]
        assert "Radio unavailable" in recording.errors[-1]
        await hub.close()

    asyncio.run(scenario())


def test_cancel_before_connection_task_starts_clears_session():
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        await hub.scan()
        await hub.connect("fake:a")
        await hub.disconnect("fake:a")
        assert not hub._tasks
        assert hub.sessions["fake:a"].status == SessionStatus.DISCONNECTED
        await hub.close()

    asyncio.run(scenario())


def test_saved_device_resolves_and_connects_without_manual_scan():
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        device = transport.devices[0]
        try:
            await hub.reconnect(device)
            await hub.reconnect(device)
            await wait_until(lambda: len(recording.states) == 1)
            assert transport.created == 1
            assert hub.sessions[device.id].status == SessionStatus.CONNECTED
            assert recording.scanning == [True, False]
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_missing_saved_device_reports_failure_and_can_be_retried():
    async def scenario():
        transport = FakeTransport()
        device = transport.devices[0]
        transport.devices = []
        hub, recording = make_hub(transport)
        try:
            await hub.reconnect(device)
            await wait_until(lambda: not hub._tasks)
            assert hub.sessions[device.id].status == SessionStatus.FAILED
            assert "Device not found" in recording.errors[-1]
            transport.devices = [device]
            await hub.reconnect(device)
            await wait_until(lambda: len(recording.states) == 1)
            assert hub.sessions[device.id].status == SessionStatus.CONNECTED
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_reconnect_waits_for_scan_and_can_be_cancelled_during_discovery():
    async def scenario():
        transport = FakeTransport()
        original_discover = transport.discover
        gate = asyncio.Event()

        async def discover():
            await gate.wait()
            return await original_discover()

        transport.discover = discover
        hub, recording = make_hub(transport)
        scan = asyncio.create_task(hub.scan())
        try:
            await wait_until(lambda: hub._scanning)
            await hub.reconnect(transport.devices[0])
            await asyncio.sleep(0)
            await hub.disconnect(transport.devices[0].id)
            assert not hub._tasks
            assert hub.sessions["fake:a"].status == SessionStatus.DISCONNECTED
            assert transport.created == 0
            gate.set()
            await scan
            await hub.reconnect(transport.devices[0])
            await wait_until(lambda: len(recording.states) == 1)
        finally:
            gate.set()
            await scan
            await hub.close()

    asyncio.run(scenario())


def test_repeated_disconnect_waits_for_cleanup_without_cancelling_it_again():
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        gate = asyncio.Event()
        closing = asyncio.Event()
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 1)
            connection = transport.connections["fake:a"]
            original_close = connection.close

            async def close():
                closing.set()
                await gate.wait()
                await original_close()

            connection.close = close
            first = asyncio.create_task(hub.disconnect("fake:a"))
            await closing.wait()
            second = asyncio.create_task(hub.disconnect("fake:a"))
            await asyncio.sleep(0)
            gate.set()
            await asyncio.gather(first, second)
            assert connection.closed
            assert not hub._tasks
            assert hub.sessions["fake:a"].status == SessionStatus.DISCONNECTED
        finally:
            gate.set()
            await hub.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("reconnect", [False, True])
def test_profile_read_rejects_a_connection_that_closed_while_waiting(reconnect):
    async def scenario():
        transport = FakeTransport()
        hub, recording = make_hub(transport)
        gate, reading = asyncio.Event(), asyncio.Event()
        task = None
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: len(recording.states) == 1)
            old = transport.connections["fake:a"]

            async def delayed_read(channel):
                reading.set()
                await gate.wait()
                return old.payload

            old.read = delayed_read
            task = asyncio.create_task(hub.read_profile("fake:a", "lumaseq", old))
            await reading.wait()
            await hub.disconnect("fake:a")
            if reconnect:
                await hub.connect("fake:a")
                await wait_until(lambda: len(recording.states) == 2)
            gate.set()
            with pytest.raises(RuntimeError, match="no longer active"):
                await task
            if reconnect:
                assert hub.profile_state("fake:a", "lumaseq") == recording.states[-1][2]
        finally:
            gate.set()
            if task is not None:
                await asyncio.gather(task, return_exceptions=True)
            await hub.close()

    asyncio.run(scenario())
