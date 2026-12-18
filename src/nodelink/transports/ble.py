"""BLE adapter; all Bleak objects stay on the hub's asyncio loop."""

from bleak import BleakClient, BleakScanner

from nodelink.core.contracts import DeviceInfo, TransportDefinition


class BleConnection:
    def __init__(self, raw_device, disconnected):
        self._client = BleakClient(
            raw_device,
            disconnected_callback=lambda client: disconnected(),
            winrt={"use_cached_services": False},
        )

    @property
    def is_connected(self):
        return self._client.is_connected

    @property
    def services(self):
        return frozenset(service.uuid.lower() for service in self._client.services)

    @property
    def channels(self):
        return frozenset(
            characteristic.uuid.lower()
            for service in self._client.services
            for characteristic in service.characteristics
        )

    @property
    def max_write_size(self):
        return max(20, min(244, self._client.mtu_size - 3))

    async def open(self):
        await self._client.connect()

    async def close(self):
        # WinRT GATT objects must be disposed even after a remote reboot.
        await self._client.disconnect()

    async def read(self, channel):
        return bytes(await self._client.read_gatt_char(channel, use_cached=False))

    async def subscribe(self, channel, callback):
        await self._client.start_notify(channel, lambda characteristic, data: callback(bytes(data)))

    async def prepare_firmware(self):
        import sys

        if sys.platform != "darwin":
            await self._client.pair()

    async def write_unacknowledged(self, channel, payload):
        await self._client.write_gatt_char(channel, payload, response=False)

    async def write(self, channel, payload):
        await self._client.write_gatt_char(channel, payload, response=True)


class BleTransport:
    def __init__(self):
        self._devices = {}

    async def discover(self):
        advertisements = await BleakScanner.discover(timeout=5, return_adv=True)
        result = []
        for raw_device, advertisement in advertisements.values():
            device_id = f"ble:{raw_device.address}"
            self._devices[device_id] = raw_device
            result.append(
                DeviceInfo(
                    id=device_id,
                    name=advertisement.local_name or raw_device.name or "Unnamed device",
                    address=raw_device.address,
                    transport="ble",
                )
            )
        return result

    def create_connection(self, device, disconnected):
        return BleConnection(self._devices[device.id], disconnected)


TRANSPORT = TransportDefinition("ble", BleTransport)
