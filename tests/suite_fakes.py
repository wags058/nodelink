"""Reactive boards for exercising suite commands, timing faults, and cleanup."""

import asyncio
import struct

from nodelink.protocols.lumaseq import (
    COMMAND_UUID,
    SERVICE_UUID,
    STATE_UUID,
    SequencerMode,
)
from nodelink.protocols.lumaseq_timing import TIMING_UUID
from tests.fakes import FakeTransport
from tests.timing_fakes import timing_packet


class SuiteConnection:
    def __init__(self, callback, original, transport):
        self.callback = callback
        self.transport = transport
        self.mode, self.running, self.interval = original
        self.original = original
        self.revision = 10
        self.sequence = 1
        self.uptime = 10000
        self.phase = 0
        self.mask = self.steps[0] if self.running else 0
        self.services = frozenset({SERVICE_UUID})
        self.channels = frozenset({STATE_UUID, COMMAND_UUID, TIMING_UUID})
        self.notifications = {}
        self.writes = []
        self.closed = False
        self.is_connected = False
        self._ticker = None
        self.gate = None

    @property
    def steps(self):
        return (1, 2, 4, 8) if self.mode == SequencerMode.CHASE else (5, 10)

    @property
    def payload(self):
        return struct.pack("<BBHI", self.mode, self.running, self.interval, self.revision)

    @property
    def timing_payload(self):
        mask = self.mask
        if self.transport.wrong_pattern and self.running and self.interval in (100, 500, 1000):
            mask = 3
        return timing_packet(self.sequence, self.uptime, mask)

    async def open(self):
        self.is_connected = True
        self._ticker = asyncio.create_task(self._ticks())

    async def close(self):
        self.closed = True
        self.is_connected = False
        if self._ticker is not None:
            self._ticker.cancel()
            await asyncio.gather(self._ticker, return_exceptions=True)
        self.callback()

    async def _ticks(self):
        while True:
            await asyncio.sleep(self.transport.wall_step)
            if self.gate is not None:
                await self.gate.wait()
            if self.running:
                self.phase = (self.phase + 1) % len(self.steps)
                self.mask = self.steps[self.phase]
                self.uptime += self.interval + self.transport.timing_error_ms
                self.sequence = (self.sequence + 1) & 0xFFFFFFFF
                self._notify_timing()

    def _notify_timing(self):
        if self.transport.no_timing:
            return
        if self.transport.drop_every and self.sequence % self.transport.drop_every == 0:
            return
        callback = self.notifications.get(TIMING_UUID)
        if callback:
            callback(self.timing_payload)

    def _output(self):
        self.phase = 0
        self.mask = self.steps[0] if self.running else 0
        self.uptime += 1
        self.sequence = (self.sequence + 1) & 0xFFFFFFFF
        self._notify_timing()

    async def read(self, channel):
        if not self.is_connected:
            raise RuntimeError("Disconnected")
        return self.timing_payload if channel == TIMING_UUID else self.payload

    async def subscribe(self, channel, callback):
        self.notifications[channel] = callback
        callback(await self.read(channel))

    async def write(self, channel, payload):
        if not self.is_connected:
            raise RuntimeError("Disconnected")
        self.writes.append((channel, payload))
        if self.transport.fail_write_number == len(self.writes):
            raise RuntimeError("Simulated write rejection")
        operation, value = struct.unpack("<BH", payload)
        if self.transport.fail_restore and operation == 3 and value == self.original[2]:
            raise RuntimeError("Simulated restoration rejection")
        changed = False
        if operation == 1 and self.mode != value:
            self.mode = SequencerMode(value)
            self._output()
            changed = True
        elif operation == 2 and self.running != bool(value):
            self.running = bool(value)
            self._output()
            changed = True
        elif operation == 3 and self.interval != value:
            self.interval = value
            changed = True
        if changed:
            self.revision = (self.revision + 1) & 0xFFFFFFFF
            callback = self.notifications.get(STATE_UUID)
            if callback:
                callback(self.payload)
        # Yield so cancellation can exercise command/feedback boundaries.
        await asyncio.sleep(0)


class SuiteTransport(FakeTransport):
    def __init__(self):
        super().__init__()
        self.wall_step = 0.001
        self.timing_error_ms = 0
        self.wrong_pattern = False
        self.no_timing = False
        self.drop_every = 0
        self.fail_write_number = 0
        self.fail_restore = False
        self.originals = {
            "fake:a": (SequencerMode.PAIRS, True, 700),
            "fake:b": (SequencerMode.CHASE, False, 300),
        }

    def create_connection(self, device, callback):
        connection = SuiteConnection(callback, self.originals[device.id], self)
        self.connections[device.id] = connection
        self.created += 1
        return connection
