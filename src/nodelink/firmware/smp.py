"""MCUmgr SMP v1 over an existing transport connection."""

import asyncio
import hashlib
import struct

import cbor2

from nodelink.firmware.package import SMP_CHANNEL


class SmpClient:
    def __init__(self, connection):
        self.connection = connection
        self.sequence = 0
        self.pending = None
        self.buffer = bytearray()
        self.lock = asyncio.Lock()

    async def start(self):
        await self.connection.subscribe(SMP_CHANNEL, self.receive)
        return self

    def receive(self, data):
        self.buffer.extend(data)
        if len(self.buffer) > 8192:
            self.buffer.clear()
            return
        while len(self.buffer) >= 8:
            op, flags, length, group, seq, command = struct.unpack_from(">BBHHBB", self.buffer)
            total = 8 + length
            if total > 8192:
                self.buffer.clear()
                return
            if len(self.buffer) < total:
                return
            payload = bytes(self.buffer[8:total])
            del self.buffer[:total]
            pending = self.pending
            if pending is None or (op, group, seq, command) != pending[:4]:
                continue
            future = pending[4]
            if future.done():
                continue
            try:
                value = cbor2.loads(payload)
                if not isinstance(value, dict):
                    raise ValueError("SMP response is not a map.")
                if value.get("rc", 0) or value.get("err", {}).get("rc", 0):
                    raise RuntimeError("Board rejected SMP request: " + str(value))
                future.set_result(value)
            except Exception as exc:
                future.set_exception(exc)

    async def request(self, op, group, command, data=None, *, timeout=20):
        async with self.lock:
            self.sequence = (self.sequence + 1) & 255
            payload = cbor2.dumps(data or {})
            packet = (
                struct.pack(">BBHHBB", op, 0, len(payload), group, self.sequence, command) + payload
            )
            future = asyncio.get_running_loop().create_future()
            self.pending = (op + 1, group, self.sequence, command, future)
            self.buffer.clear()
            try:
                async with asyncio.timeout(timeout):
                    size = getattr(self.connection, "max_write_size", 20)
                    for offset in range(0, len(packet), size):
                        write = getattr(
                            self.connection, "write_unacknowledged", self.connection.write
                        )
                        await write(SMP_CHANNEL, packet[offset : offset + size])
                    while not future.done():
                        if not getattr(self.connection, "is_connected", True):
                            raise ConnectionError(
                                "Board disconnected during the firmware operation. Reconnect or reset before retrying."
                            )
                        await asyncio.wait((future,), timeout=0.25)
                    return future.result()
            except TimeoutError as exc:
                raise RuntimeError(
                    f"No SMP reply for group {group}, command {command}. Check the board connection or reset it before retrying."
                ) from exc
            finally:
                self.pending = None
                if not future.done():
                    future.cancel()

    async def images(self):
        result = await self.request(0, 1, 0)
        images = result.get("images")
        if not isinstance(images, list) or not images:
            raise ValueError("Board did not report any MCUboot images.")
        return images

    async def upload(self, image, progress, cancelled, *, upgrade_only=True):
        offset, attempts = 0, 0
        digest = hashlib.sha256(image).digest()
        while offset < len(image):
            if cancelled():
                raise asyncio.CancelledError()
            data = {"off": offset, "data": image[offset : offset + 384]}
            if offset == 0:
                data.update({"len": len(image), "sha": digest, "image": 0, "upgrade": upgrade_only})
            response = await self.request(2, 1, 1, data, timeout=45)
            next_offset = response.get("off")
            if type(next_offset) is not int or not 0 <= next_offset <= len(image):
                raise ValueError("Board returned an invalid upload offset.")
            if response.get("match") is False:
                raise ValueError("Board rejected the uploaded image checksum.")
            attempts = attempts + 1 if next_offset <= offset else 0
            if attempts > 3:
                raise RuntimeError("Upload stopped making progress. Retry the update.")
            offset = next_offset
            progress(offset, len(image))
        return await self.images()
