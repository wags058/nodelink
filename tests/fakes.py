import asyncio
import struct

from nodelink.core.contracts import DeviceInfo
from nodelink.core.hub import HubEvents
from nodelink.protocols.lumaseq import COMMAND_UUID, SERVICE_UUID, STATE_UUID


class FakeConnection:
    def __init__(self, callback, payload, gate=None):
        self.callback = callback
        self.payload = payload
        self.gate = gate
        self.is_connected = False
        self.services = frozenset({SERVICE_UUID})
        self.channels = frozenset({STATE_UUID, COMMAND_UUID})
        self.notifications = {}
        self.writes = []
        self.closed = False

    async def open(self):
        if self.gate is not None:
            await self.gate.wait()
        self.is_connected = True

    async def close(self):
        self.closed = True
        self.is_connected = False
        self.callback()

    async def read(self, channel):
        return self.payload

    async def subscribe(self, channel, callback):
        self.notifications[channel] = callback
        callback(self.payload)

    async def write(self, channel, payload):
        self.writes.append((channel, payload))

    def emit(self, mode, running, interval, revision):
        self.payload = struct.pack("<BBHI", mode, running, interval, revision)
        self.notifications[STATE_UUID](self.payload)


class FakeTransport:
    def __init__(self):
        self.devices = [
            DeviceInfo("fake:a", "Board A", "A", "fake"),
            DeviceInfo("fake:b", "Other MCU", "B", "fake"),
        ]
        self.connections = {}
        self.created = 0
        self.gate = None
        self.fail_factory = False
        self.fail_scan = False
        self.bad_packet = False
        self.generic = False

    async def discover(self):
        if self.fail_scan:
            raise RuntimeError("Radio unavailable")
        return self.devices

    def create_connection(self, device, callback):
        if self.fail_factory:
            raise RuntimeError("Client construction failed")
        self.created += 1
        payload = struct.pack(
            "<BBHI", 0 if device.id == "fake:a" else 1,
            1, 200 if device.id == "fake:a" else 500, 10
        )
        connection = FakeConnection(
            callback, b"bad" if self.bad_packet else payload, self.gate
        )
        if self.generic:
            connection.services = frozenset()
            connection.channels = frozenset()
        self.connections[device.id] = connection
        return connection


class Recording:
    def __init__(self):
        self.devices = []
        self.sessions = []
        self.states = []
        self.errors = []
        self.scanning = []
        self.diagnostics = []

    def events(self):
        return HubEvents(
            self.devices.append,
            self.sessions.append,
            lambda device, profile, state: self.states.append((device, profile, state)),
            self.errors.append,
            self.scanning.append,
            self.diagnostics.append,
        )


async def wait_until(predicate):
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0)
