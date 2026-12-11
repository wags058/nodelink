"""A cancellable, bounded observer of one claimed hub connection."""

import asyncio
from collections import deque
from time import monotonic

from nodelink.core.contracts import SessionStatus
from nodelink.protocols.lumaseq import encode_running
from nodelink.protocols.lumaseq_timing import newer_timing


class SuiteCancelled(Exception):
    pass


class LinkLost(Exception):
    pass


class BoardProbe:
    def __init__(self, hub, device_id, options):
        self.hub, self.device_id, self.options = hub, device_id, options
        self.owner = object()
        self.connection = None
        self.cancel_requested = False
        self.restoring = False
        self.changed = asyncio.Event()
        self.samples = deque(maxlen=512)
        self.overflow = False

    def cancel(self):
        self.cancel_requested = True
        self.changed.set()

    def check(self):
        if self.cancel_requested and not self.restoring:
            raise SuiteCancelled("Cancelled by user.")
        info = self.hub.sessions.get(self.device_id)
        if (self.connection is None or info is None
                or info.status != SessionStatus.CONNECTED
                or self.hub._connections.get(self.device_id) is not self.connection):
            raise LinkLost("The original board connection was lost.")

    async def claim(self):
        if self.cancel_requested:
            raise SuiteCancelled("Cancelled before testing.")
        self.connection = await asyncio.wait_for(
            self.hub.claim_commands(self.device_id, self.owner),
            self.options.operation_timeout,
        )
        self.hub.add_listener(self.device_id, self)

    def release(self):
        self.hub.remove_listener(self.device_id, self)
        self.hub.release_commands(self.device_id, self.owner)

    def on_session(self, info):
        self.changed.set()

    def on_state(self, profile_id, state):
        if profile_id == "lumaseq.timing":
            if len(self.samples) == self.samples.maxlen:
                self.overflow = True
            self.samples.append(state)
        self.changed.set()

    async def read(self, profile_id):
        self.check()
        state = await asyncio.wait_for(
            self.hub.read_profile(self.device_id, profile_id, self.connection),
            self.options.operation_timeout,
        )
        self.check()
        return state

    async def send(self, packets):
        self.check()
        await asyncio.wait_for(
            self.hub.send_commands(self.device_id, "lumaseq", packets, owner=self.owner),
            self.options.operation_timeout,
        )
        self.check()

    async def pause(self, timeout):
        self.check()
        try:
            await asyncio.wait_for(self.changed.wait(), max(0.001, min(timeout, 0.1)))
        except TimeoutError:
            pass
        self.changed.clear()
        self.check()

    async def apply(self, fields, packets):
        await self.send(packets)
        deadline = monotonic() + self.options.operation_timeout
        while True:
            state = await self.read("lumaseq")
            if state.fields == fields:
                return state
            if monotonic() >= deadline:
                raise RuntimeError(f"Settings feedback remained {state.fields}; expected {fields}.")
            await self.pause(deadline - monotonic())

    def reset_capture(self):
        self.samples.clear()
        self.overflow = False

    async def capture(self, anchor, count, interval_ms):
        captured = []
        previous = anchor
        deadline = monotonic() + self.options.operation_timeout + (count + 2) * interval_ms / 1000
        while True:
            self.check()
            while self.samples and len(captured) < count:
                sample = self.samples.popleft()
                if newer_timing(sample, previous):
                    captured.append(sample)
                    previous = sample
            if len(captured) == count or monotonic() >= deadline:
                return tuple(captured), self.overflow
            await self.pause(deadline - monotonic())
