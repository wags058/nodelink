"""Telemetry-only simulated input for tests; production uses the BLE characteristic."""

import struct

from nodelink.protocols.board_monitor import MONITOR_UUID, SERVICE_UUID
from tests.fakes import FakeTransport


def monitor_packet(
    sequence=1, uptime=1000, temp=2650, mv=1800, rssi=-65, flags=7, version=1, reserved=0
):
    return struct.pack("<BBhHbBIQ", version, flags, temp, mv, rssi, reserved, sequence, uptime)


class MonitorTransport(FakeTransport):
    def create_connection(self, device, callback):
        connection = super().create_connection(device, callback)
        connection.services |= {SERVICE_UUID}
        connection.channels |= {MONITOR_UUID}
        connection.monitor_payload = monitor_packet()
        original_read, original_subscribe = connection.read, connection.subscribe

        async def read(channel):
            if channel == MONITOR_UUID:
                return connection.monitor_payload
            return await original_read(channel)

        async def subscribe(channel, receive):
            if channel == MONITOR_UUID:
                connection.notifications[channel] = receive
                receive(connection.monitor_payload)
            else:
                await original_subscribe(channel, receive)

        def emit_monitor(**kwargs):
            connection.monitor_payload = monitor_packet(**kwargs)
            connection.notifications[MONITOR_UUID](connection.monitor_payload)

        connection.read, connection.subscribe = read, subscribe
        connection.emit_monitor = emit_monitor
        return connection
