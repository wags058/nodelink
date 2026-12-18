import asyncio

from nodelink.transports.ble import BleConnection


def test_remote_disconnect_still_disposes_backend_service_objects():
    class Client:
        is_connected = False
        cleaned = False

        async def disconnect(self):
            self.cleaned = True

    connection = BleConnection.__new__(BleConnection)
    connection._client = Client()
    asyncio.run(connection.close())
    assert connection._client.cleaned
