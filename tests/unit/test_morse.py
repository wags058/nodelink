import asyncio
import struct
from types import SimpleNamespace

import pytest

from nodelink.morse import MorseRunner
from nodelink.profiles.morse import PROFILE
from nodelink.protocols.morse import (
    CAPACITY,
    UINT32_MASK,
    MorseState,
    Status,
    data_packet,
    finish_packet,
    iter_chunks,
    iter_symbols,
    start_packet,
    stop_packet,
)


def test_normalization_and_unlimited_chunking():
    assert "".join(iter_symbols("Café\nSOS 🐈 123!")) == "CAFE SOS 123!"
    text = "SOS " * 30000
    chunks = list(iter_chunks(text))
    assert b"".join(chunks).decode() == text
    assert all(1 <= len(chunk) <= 15 for chunk in chunks)
    assert max(len(data_packet(1, c)) for c in chunks) == 20


def test_protocol_and_discovery():
    assert start_packet(1, 150) == struct.pack("<BIH", 1, 1, 150)
    assert stop_packet(1) == struct.pack("<BI", 3, 1)
    assert finish_packet(1) == struct.pack("<BI", 4, 1)
    state = MorseState.from_bytes(struct.pack("<BBBBIIII", 1, 1, 4, 63, 1, 1, 0, 2))
    assert state.active and state.mask == 4
    assert PROFILE.matches(
        SimpleNamespace(
            services={PROFILE.service}, channels={PROFILE.command_channel, PROFILE.state_channel}
        )
    )
    assert not PROFILE.matches(SimpleNamespace(services=set(), channels=set()))


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        bytes(20),
        struct.pack("<BBBBIIII", 1, 1, 2, 64, 1, 0, 0, 0),
        struct.pack("<BBBBIIII", 1, 1, 0, 65, 1, 0, 0, 0),
        struct.pack("<BBBBIIII", 1, 1, 0, 64, 1, 0, 10, 0),
    ],
)
def test_reject_invalid_state(payload):
    with pytest.raises(ValueError):
        MorseState.from_bytes(payload)


@pytest.mark.parametrize("data", [b"", b"E" * 16, b"lower", b"\xff"])
def test_reject_invalid_chunks(data):
    with pytest.raises(ValueError):
        data_packet(1, data)


class FakeHub:
    def __init__(self, *, block=False, fail=False):
        self.connection = SimpleNamespace(is_connected=True)
        self.owner = None
        self.state = MorseState(Status.IDLE, 0, CAPACITY, 0, 0, 0, 0)
        self.pending = 0
        self.finished = False
        self.block = block
        self.fail = fail
        self.frames = []
        self.peak = 0
        self.interrupt = False

    async def claim_commands(self, device_id, owner):
        if self.owner is not None:
            raise RuntimeError("busy")
        self.owner = owner
        return self.connection

    def release_commands(self, device_id, owner):
        if self.owner is owner:
            self.owner = None

    def replace(self, **kwargs):
        from dataclasses import replace

        self.state = replace(self.state, revision=self.state.revision + 1, **kwargs)

    async def send_command(self, device_id, profile_id, packet, *, owner):
        assert owner is self.owner and profile_id == "morse"
        self.frames.append(packet)
        op, run_id = struct.unpack_from("<BI", packet)
        if op == 1:
            self.pending = 0
            self.replace(status=Status.WAITING, run_id=run_id, accepted=0, completed=0, free=64)
        elif op == 2:
            if self.fail:
                raise RuntimeError("simulated failed write")
            length = len(packet) - 5
            assert length <= self.state.free
            self.pending += length
            self.peak = max(self.peak, self.pending)
            self.replace(
                status=Status.PLAYING,
                free=64 - self.pending,
                accepted=(self.state.accepted + length) & UINT32_MASK,
            )
        elif op == 3:
            self.pending = 0
            self.replace(status=Status.STOPPED, mask=0, free=64)
        elif op == 4:
            self.finished = True

    async def read_profile(self, device_id, profile_id, connection):
        if not connection.is_connected:
            raise RuntimeError("The board disconnected.")
        if self.interrupt and self.pending:
            self.replace(status=Status.STOPPED, mask=0)
        elif self.pending and not self.block:
            self.pending -= 1
            self.replace(completed=(self.state.completed + 1) & UINT32_MASK, free=64 - self.pending)
        if self.finished and not self.pending and self.state.active:
            self.replace(status=Status.COMPLETE)
        return self.state


def test_long_stream_respects_backpressure_and_completes(monkeypatch):
    original_sleep = asyncio.sleep

    async def fast_sleep(delay):
        await original_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", fast_sleep)

    async def scenario():
        hub = FakeHub()
        events = []
        runner = MorseRunner(hub, events.append)
        await runner.run("one", "SOS " * 1000, 100)
        assert hub.peak <= CAPACITY
        assert events[-1]["phase"] == "complete"
        assert events[-1]["completed"] == 4000
        assert all(len(frame) <= 20 for frame in hub.frames)
        assert hub.owner is None and not runner.runs
        assert not any(frame[0] == 3 for frame in hub.frames)

    asyncio.run(scenario())


def test_stop_clears_board_and_releases_ownership():
    async def scenario():
        hub = FakeHub(block=True)
        events = []
        runner = MorseRunner(hub, events.append)
        task = asyncio.create_task(runner.run("one", "E" * 100))
        for _ in range(100):
            await asyncio.sleep(0.001)
            if hub.pending:
                break
        assert hub.pending
        await runner.cancel("one")
        await task
        assert hub.state.status == Status.STOPPED
        assert events[-1]["phase"] == "stopped"
        assert hub.owner is None and not runner.runs

    asyncio.run(scenario())


def test_write_failure_stops_board_and_reports_error():
    async def scenario():
        hub = FakeHub(fail=True)
        events = []
        await MorseRunner(hub, events.append).run("one", "SOS")
        assert events[-1]["phase"] == "error"
        assert "simulated failed write" in events[-1]["message"]
        assert hub.state.status == Status.STOPPED and hub.owner is None

    asyncio.run(scenario())


def test_empty_message_and_claim_failure_leave_no_run():
    async def scenario():
        hub = FakeHub()
        events = []
        runner = MorseRunner(hub, events.append)
        await runner.run("one", "🐈")
        assert events[-1]["phase"] == "error" and hub.frames == []
        owner = hub.owner = object()
        await runner.run("one", "E")
        assert events[-1]["phase"] == "error" and hub.owner is owner
        assert not runner.runs

    asyncio.run(scenario())


def test_board_button_stop_is_not_reported_as_success():
    async def scenario():
        hub = FakeHub()
        hub.interrupt = True
        events = []
        await MorseRunner(hub, events.append).run("one", "SOS")
        assert events[-1]["phase"] == "stopped"
        assert hub.owner is None

    asyncio.run(scenario())


def test_disconnect_releases_the_run_without_reporting_completion():
    async def scenario():
        hub = FakeHub(block=True)
        events = []
        runner = MorseRunner(hub, events.append)
        task = asyncio.create_task(runner.run("one", "E" * 100))
        for _ in range(100):
            await asyncio.sleep(0.001)
            if hub.pending:
                break
        assert hub.pending
        hub.connection.is_connected = False
        await asyncio.wait_for(task, 1)
        assert events[-1]["phase"] == "error"
        assert "disconnected" in events[-1]["message"]
        assert hub.owner is None and not runner.runs

    asyncio.run(scenario())


def test_shutdown_during_stop_still_releases_ownership():
    async def scenario():
        entered_stop = asyncio.Event()

        class SlowStopHub(FakeHub):
            async def send_command(self, device_id, profile_id, packet, *, owner):
                if packet[0] == 3:
                    entered_stop.set()
                    await asyncio.Event().wait()
                await super().send_command(device_id, profile_id, packet, owner=owner)

        hub = SlowStopHub(block=True)
        events = []
        runner = MorseRunner(hub, events.append)
        task = asyncio.create_task(runner.run("one", "E" * 100))
        for _ in range(100):
            await asyncio.sleep(0.001)
            if hub.pending:
                break
        assert hub.pending
        task.cancel()
        await asyncio.wait_for(entered_stop.wait(), 1)
        await asyncio.wait_for(runner.close(), 1)
        await task
        assert hub.owner is None and not runner.runs
        assert not events[-1]["active"]
        assert "Stop was not confirmed" in events[-1]["message"]

    asyncio.run(scenario())


def test_controller_stops_morse_before_closing_the_connection():
    from nodelink.ui.controller import AppController

    async def scenario():
        calls = []

        class Runner:
            async def cancel(self, device):
                calls.append(("stop", device))

        class Hub:
            async def disconnect(self, device):
                calls.append(("disconnect", device))

        controller = SimpleNamespace(_morse=Runner(), _hub=Hub())
        await AppController._disconnect_device(controller, "one")
        assert calls == [("stop", "one"), ("disconnect", "one")]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "message, expected",
    [
        ("SOS", "... --- ..."),
        ("Hello", ".... . .-.. .-.. ---"),
        ("S O S", "... / --- / ..."),
        ("Café", "-.-. .- ..-. ."),
        ("🐈", ""),
        ("e🐈t", ". / -"),
        ("?", "..--.."),
        ("   ", ""),
    ],
)
def test_morse_conversion_matches_normalized_transmission(message, expected):
    from nodelink.protocols.morse import MORSE_CODES, morse_preview

    assert morse_preview(message) == expected
    symbols = b"".join(iter_chunks(message)).decode().strip()
    assert morse_preview(message) == " ".join(
        "/" if character == " " else MORSE_CODES[character] for character in symbols
    )


def test_reported_playback_position_and_preview_offsets():
    from nodelink.profiles.morse_playback import PROFILE as playback_profile
    from nodelink.protocols.morse import MorsePlayback, build_morse_preview

    position = MorsePlayback.from_bytes(struct.pack("<BBBBIII", 1, 1, 4, 2, 77, 0, 9))
    assert position.symbol == 2 and position.character == 0 and position.run_id == 77
    model = build_morse_preview("S O")
    assert model.text == "... / ---"
    assert model.symbol_range(0, 2, 4) == (2, 3)
    assert model.symbol_range(2, 1, 1) == (7, 8)
    assert model.symbol_range(1, 0, 4) is None
    assert model.symbol_range(0, 3, 4) is None
    assert model.symbol_range(0, 0, 1) is None
    assert playback_profile.matches(
        SimpleNamespace(
            services={playback_profile.service}, channels={playback_profile.state_channel}
        )
    )
    assert not playback_profile.matches(
        SimpleNamespace(services={playback_profile.service}, channels={PROFILE.state_channel})
    )


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        bytes(16),
        struct.pack("<BBBBIII", 1, 1, 2, 0, 77, 0, 1),
        struct.pack("<BBBBIII", 1, 1, 4, 7, 77, 0, 1),
    ],
)
def test_invalid_playback_position_is_rejected(payload):
    from nodelink.protocols.morse import MorsePlayback

    with pytest.raises(ValueError):
        MorsePlayback.from_bytes(payload)
