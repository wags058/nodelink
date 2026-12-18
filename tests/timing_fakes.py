"""Optional timing characteristic on otherwise unchanged simulated boards."""

import struct

from nodelink.protocols.lumaseq_timing import TIMING_UUID
from tests.fakes import FakeTransport


def timing_packet(sequence=1, uptime_ms=1000, mask=1):
    return struct.pack("<BBBBIQ", 1, int(mask != 0), mask, 0, sequence, uptime_ms)


class TimingTransport(FakeTransport):
    def __init__(self):
        super().__init__()
        self.bad_timing = False
        self.fail_timing_subscribe = False
        self.fail_timing_read = False

    def create_connection(self, device, callback):
        connection = super().create_connection(device, callback)
        connection.channels |= {TIMING_UUID}
        connection.timing_payload = b"bad" if self.bad_timing else timing_packet()
        original_read = connection.read
        original_subscribe = connection.subscribe

        async def read(channel):
            if channel == TIMING_UUID:
                if self.fail_timing_read:
                    raise RuntimeError("Timing read failed")
                return connection.timing_payload
            return await original_read(channel)

        async def subscribe(channel, receive):
            if channel == TIMING_UUID:
                if self.fail_timing_subscribe:
                    raise RuntimeError("Timing subscription failed")
                connection.notifications[channel] = receive
                receive(connection.timing_payload)
            else:
                await original_subscribe(channel, receive)

        def emit_timing(sequence, uptime_ms, mask=1):
            connection.timing_payload = timing_packet(sequence, uptime_ms, mask)
            connection.notifications[TIMING_UUID](connection.timing_payload)

        connection.read = read
        connection.subscribe = subscribe
        connection.emit_timing = emit_timing
        return connection
