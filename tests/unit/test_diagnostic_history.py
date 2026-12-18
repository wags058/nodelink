import asyncio
import csv
from datetime import datetime, timedelta, timezone

import pytest

from nodelink.core.contracts import SessionStatus
from nodelink.core.diagnostics import (
    CSV_FIELDS,
    DiagnosticEvent,
    DiagnosticHistory,
    export_csv,
)
from nodelink.core.hub import DeviceHub
from nodelink.profiles.lumaseq import PROFILE
from tests.fakes import FakeTransport, Recording, wait_until


def test_history_is_bounded_per_board_and_snapshots_survive_clear():
    history = DiagnosticHistory(limit=3)
    for index in range(5):
        history.append(DiagnosticEvent("a", "State", str(index)))
    history.append(DiagnosticEvent("b", "Error", "Other board"))
    snapshot = history.snapshot("a")
    assert [event.message for event in snapshot] == ["2", "3", "4"]
    history.clear("a")
    assert history.snapshot("a") == ()
    assert history.snapshot("b")[0].message == "Other board"
    assert len(snapshot) == 3
    history.append(DiagnosticEvent("a", "Connection", "Reconnected"))
    assert len(history.snapshot("a")) == 1
    assert history.snapshot("unknown") == ()
    with pytest.raises(ValueError):
        DiagnosticHistory(limit=0)


def test_csv_contains_device_identity_utc_and_exact_escaped_snapshot(tmp_path):
    timestamp = datetime(2026, 12, 10, 18, 1, 2, 345000, tzinfo=timezone(timedelta(hours=-6)))
    event = DiagnosticEvent(
        "ble:AA:BB",
        "Error",
        'Comma, quote " and newline\nplus \u03a9',
        "lumaseq",
        timestamp,
    )
    path = tmp_path / "session.csv"
    export_csv(path, (event,))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows == [
        list(CSV_FIELDS),
        ["2026-12-11T00:01:02.345+00:00", "ble:AA:BB", "Error", "lumaseq", event.message],
    ]
    assert DiagnosticEvent("a", "State", "hello").timestamp.utcoffset() == timedelta(0)


def test_hub_records_real_lifecycle_and_filtered_states_for_each_board():
    async def scenario():
        transport = FakeTransport()
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        try:
            await hub.scan()
            for device in transport.devices:
                await hub.connect(device.id)
            await wait_until(lambda: len(recording.states) == 2)
            a, b = transport.devices
            states = [event for event in recording.diagnostics if event.kind == "State"]
            assert len(states) == 2  # Initial read duplicates the subscription snapshot.
            assert states[0].profile_id == "lumaseq"
            before = len(recording.diagnostics)
            transport.connections[a.id].emit(1, 0, 900, 9)  # Stale revision.
            assert len(recording.diagnostics) == before
            transport.connections[b.id].emit(1, 0, 600, 11)
            assert recording.diagnostics[-1].device_id == b.id
            assert "600 ms" in recording.diagnostics[-1].message
            await hub.disconnect(a.id)
            events = [event for event in recording.diagnostics if event.device_id == a.id]
            assert [event.message for event in events if event.kind == "Connection"] == [
                "Connecting",
                "Connected",
                "Disconnecting",
                "Disconnected",
            ]
            assert hub.sessions[b.id].status == SessionStatus.CONNECTED
            await hub.connect(a.id)
            await wait_until(lambda: len(recording.states) == 4)
            assert (
                len(
                    [
                        event
                        for event in recording.diagnostics
                        if event.device_id == a.id and event.kind == "State"
                    ]
                )
                == 2
            )
            assert all(event.timestamp.tzinfo is not None for event in events)
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_failed_batch_logs_only_attempted_packets_and_acknowledged_writes():
    async def scenario():
        transport = FakeTransport()
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        try:
            await hub.scan()
            for device in transport.devices:
                await hub.connect(device.id)
            await wait_until(lambda: len(recording.states) == 2)
            packets = (bytes([1, 1, 0]), bytes([3, 244, 1]), bytes([2, 1, 0]))
            connection = transport.connections["fake:a"]

            async def write(channel, payload):
                if payload == packets[1]:
                    raise RuntimeError("Rejected interval")

            connection.write = write
            with pytest.raises(RuntimeError, match="Rejected interval"):
                await hub.send_commands("fake:a", "lumaseq", packets)
            commands = [
                event
                for event in recording.diagnostics
                if event.kind in ("Command requested", "Command sent", "Error")
            ]
            assert [event.kind for event in commands] == [
                "Command requested",
                "Command sent",
                "Command requested",
                "Error",
            ]
            assert all(event.device_id == "fake:a" for event in commands)
            assert all(event.profile_id == "lumaseq" for event in commands)
            assert "01 01 00" in commands[1].message
            assert "03 f4 01" in commands[2].message
            assert "Rejected interval" in commands[-1].message
            assert not any("02 01 00" in event.message for event in commands)
            await hub.send_command("fake:b", "lumaseq", bytes([2, 0, 0]))
            assert recording.diagnostics[-1].device_id == "fake:b"
            assert recording.diagnostics[-1].kind == "Command sent"
        finally:
            await hub.close()

    asyncio.run(scenario())


def test_invalid_state_and_failed_reconnect_are_device_scoped():
    async def scenario():
        transport = FakeTransport()
        transport.bad_packet = True
        recording = Recording()
        hub = DeviceHub({"fake": transport}, [PROFILE], recording.events())
        try:
            await hub.scan()
            await hub.connect("fake:a")
            await wait_until(lambda: not hub._tasks)
            errors = [event for event in recording.diagnostics if event.kind == "Error"]
            assert len(errors) == 1
            assert errors[0].device_id == "fake:a"
            assert "state error" in errors[0].message
            transport.bad_packet = False
            hub.devices.clear()
            transport.devices = []
            from nodelink.core.contracts import DeviceInfo

            await hub.reconnect(DeviceInfo("fake:b", "Missing", "B", "fake"))
            await wait_until(lambda: not hub._tasks)
            assert recording.diagnostics[-1].device_id == "fake:b"
            assert "Device not found" in recording.diagnostics[-1].message
            with pytest.raises(RuntimeError, match="not connected"):
                await hub.send_command("fake:b", "lumaseq", b"")
            assert recording.diagnostics[-1].kind == "Error"
            assert "Command failed" in recording.diagnostics[-1].message
        finally:
            await hub.close()

    asyncio.run(scenario())
