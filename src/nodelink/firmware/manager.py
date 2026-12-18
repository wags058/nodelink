"""Device-scoped update ownership, test boot, health checks, confirmation."""

import asyncio

from nodelink.core.contracts import SessionStatus
from nodelink.firmware.package import SMP_SERVICE, load_package, version_tuple
from nodelink.firmware.smp import SmpClient


class FirmwareManager:
    def __init__(self, hub, publish):
        self.hub, self.publish = hub, publish
        self.runs = {}
        self.clients = {}

    def busy(self, device_id):
        return device_id in self.runs

    async def client(self, device_id, connection):
        previous = self.clients.get(device_id)
        if previous and previous[0] is connection:
            return previous[1]
        if hasattr(connection, "prepare_firmware"):
            await connection.prepare_firmware()
        client = await SmpClient(connection).start()
        self.clients[device_id] = (connection, client)
        return client

    async def cancel(self, device_id):
        run = self.runs.get(device_id)
        if run and run["cancellable"]:
            run["cancelled"] = True

    async def close(self):
        for run in self.runs.values():
            if run["cancellable"]:
                run["cancelled"] = True
        await asyncio.gather(
            *(run["task"] for run in tuple(self.runs.values())), return_exceptions=True
        )

    async def _wait(self, predicate, timeout, message):
        try:
            async with asyncio.timeout(timeout):
                while not predicate():
                    await asyncio.sleep(0.1)
        except TimeoutError as exc:
            raise RuntimeError(message) from exc
        return predicate()

    async def run(self, device_id, package_path=None):
        if device_id in self.runs:
            raise RuntimeError("A firmware operation is already running.")
        owner = object()
        run = {
            "task": asyncio.current_task(),
            "cancelled": False,
            "cancellable": package_path is not None,
        }
        self.runs[device_id] = run
        connection = None

        def emit(phase, message, **extra):
            self.publish(
                {
                    "device_id": device_id,
                    "phase": phase,
                    "message": message,
                    "active": phase not in ("complete", "error", "cancelled"),
                    "cancellable": run["cancellable"],
                    **extra,
                }
            )

        try:
            emit("inspect", "Reading installed firmware...")
            connection = await self.hub.claim_commands(device_id, owner)
            session = self.hub.sessions[device_id]
            if SMP_SERVICE not in session.services:
                raise ValueError(
                    "This firmware has no Bluetooth update service. Use J-Link Firmware first."
                )
            identity = await self.hub.read_profile(device_id, "firmware.info", connection)
            client = await self.client(device_id, connection)
            images = await client.images()
            active = next((i for i in images if i.get("active") and i.get("image", 0) == 0), None)
            if active is None:
                raise ValueError("No active application image was reported.")
            if version_tuple(identity.version) != version_tuple(active["version"]):
                raise ValueError("Application identity and MCUboot version disagree.")
            if package_path is None:
                emit(
                    "complete", "Installed firmware read.", images=images, version=identity.version
                )
                return
            package = load_package(package_path)
            if (
                identity.application != package.manifest["application"]
                or identity.board != package.manifest["board"]
            ):
                raise ValueError("Package is for a different application or board.")
            if version_tuple(package.info.version) == version_tuple(active["version"]):
                raise ValueError("This firmware version is already installed.")
            if not active.get("confirmed"):
                raise ValueError(
                    "The running firmware is not confirmed. Finish or recover its previous update first."
                )
            last_percent = -1

            def progress(offset, total):
                nonlocal last_percent
                percent = offset * 100 // total
                if percent != last_percent:
                    last_percent = percent
                    emit("upload", f"Uploading signed firmware: {percent}%", progress=percent)

            images = await client.upload(
                package.image,
                progress,
                lambda: run["cancelled"],
                upgrade_only=version_tuple(package.info.version) > version_tuple(active["version"]),
            )
            if run["cancelled"]:
                raise asyncio.CancelledError()
            uploaded = next(
                (i for i in images if i.get("slot") == 1 and i.get("hash") == package.info.hash),
                None,
            )
            if uploaded is None:
                raise ValueError("Uploaded image hash was not verified by the board.")
            # Cancellation ends here: keep the new boot transaction coherent.
            run["cancellable"] = False
            emit("activate", "Test booting the uploaded image. Keep the board powered.")
            await client.request(2, 1, 0, {"hash": package.info.hash, "confirm": False})
            await client.request(2, 0, 5)
            await self._wait(lambda: device_id not in self.hub._tasks, 25, "Board did not reboot.")
            await asyncio.sleep(1)
            emit("reconnect", "Reconnecting to verify the new application...")
            await self.hub.reconnect(session.device)
            await self._wait(
                lambda: (
                    self.hub.sessions.get(device_id).status == SessionStatus.CONNECTED
                    or device_id not in self.hub._tasks
                ),
                45,
                "Reconnect timed out.",
            )
            if self.hub.sessions[device_id].status != SessionStatus.CONNECTED:
                raise RuntimeError(
                    "New firmware did not reconnect. It remains unconfirmed; reset the board to attempt rollback."
                )
            connection = self.hub._connections[device_id]
            await self._wait(
                lambda: (
                    "firmware.info" in self.hub._receivers.get(device_id, {})
                    and "board.monitor" in self.hub._receivers.get(device_id, {})
                    and "lumaseq" in self.hub._receivers.get(device_id, {})
                ),
                45,
                "Application profiles did not initialize.",
            )
            identity = await self.hub.read_profile(device_id, "firmware.info", connection)
            if (
                identity.version != package.info.version
                or identity.board != package.manifest["board"]
                or identity.application != package.manifest["application"]
            ):
                raise RuntimeError(
                    "Application identity did not match the update. Image remains unconfirmed."
                )
            await self.hub.read_profile(device_id, "lumaseq", connection)
            await self.hub.read_profile(device_id, "board.monitor", connection)
            client = await self.client(device_id, connection)
            images = await client.images()
            active = next(
                (i for i in images if i.get("active") and i.get("hash") == package.info.hash), None
            )
            if active is None:
                raise RuntimeError("The expected image is not running. It was not confirmed.")
            emit("confirm", "Application checks passed. Confirming this firmware...")
            await client.request(2, 1, 0, {"hash": package.info.hash, "confirm": True})
            images = await client.images()
            if not any(
                i.get("active") and i.get("confirmed") and i.get("hash") == package.info.hash
                for i in images
            ):
                raise RuntimeError("Firmware confirmation could not be verified.")
            emit(
                "complete",
                "Update completed; application health and image confirmation verified.",
                progress=100,
                images=images,
                version=package.info.version,
            )
        except asyncio.CancelledError:
            emit("cancelled", "Upload cancelled. The running firmware was not replaced.")
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            if not run["cancellable"]:
                message += " Image confirmation was not completed; keep wired recovery available."
            emit("error", message)
        finally:
            self.hub.release_commands(device_id, owner)
            self.runs.pop(device_id, None)
