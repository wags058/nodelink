"""Own independent device sessions on one persistent asyncio loop."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace

from nodelink.core.contracts import (
    DeviceInfo,
    DeviceProfile,
    SessionInfo,
    SessionStatus,
    Transport,
)
from nodelink.core.diagnostics import MESSAGE_LIMIT, DiagnosticEvent


@dataclass
class HubEvents:
    devices: Callable[[list[DeviceInfo]], None]
    session: Callable[[SessionInfo], None]
    state: Callable[[str, str, object], None]
    error: Callable[[str], None]
    scanning: Callable[[bool], None]
    diagnostic: Callable[[DiagnosticEvent], None] = lambda event: None


class DeviceHub:
    def __init__(self, transports: dict[str, Transport], profiles, events: HubEvents):
        self.transports = transports
        self.profiles: tuple[DeviceProfile, ...] = tuple(profiles)
        self.events = events
        self.devices: dict[str, DeviceInfo] = {}
        self.sessions: dict[str, SessionInfo] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._connections = {}
        self._command_locks = {}
        self._command_owners = {}
        self._listeners = {}
        self._latest_states = {}
        self._receivers = {}
        self._scanning = False
        self._scan_complete = asyncio.Event()
        self._scan_complete.set()
        self._closing = False

    def _diagnostic(self, device_id, kind, message, profile_id=""):
        self.events.diagnostic(
            DiagnosticEvent(
                device_id,
                kind,
                str(message)[:MESSAGE_LIMIT],
                profile_id,
            )
        )

    def _session(self, info: SessionInfo):
        self.sessions[info.device.id] = info
        self._diagnostic(info.device.id, "Connection", info.status.value)
        if info.error:
            self._diagnostic(info.device.id, "Error", info.error)
        self.events.session(info)
        for listener in tuple(self._listeners.get(info.device.id, ())):
            listener.on_session(info)

    async def scan(self):
        if self._scanning or self._closing:
            return
        self._scanning = True
        self._scan_complete.clear()
        self.events.scanning(True)
        try:
            results = await asyncio.gather(
                *(transport.discover() for transport in self.transports.values()),
                return_exceptions=True,
            )
            discovered = []
            for result in results:
                if isinstance(result, BaseException):
                    self.events.error(f"Discovery failed: {result}")
                    continue
                discovered.extend(result)
            for device in discovered:
                self.devices[device.id] = device
            self.events.devices(sorted(discovered, key=lambda item: (item.name, item.id)))
        finally:
            self._scanning = False
            self._scan_complete.set()
            self.events.scanning(False)

    async def connect(self, device_id: str):
        if self._closing or device_id in self._tasks:
            return
        device = self.devices[device_id]
        self._session(SessionInfo(device, SessionStatus.CONNECTING))
        self._tasks[device_id] = asyncio.create_task(self._run_session(device))

    async def reconnect(self, device: DeviceInfo):
        if self._closing or device.id in self._tasks:
            return
        self._session(SessionInfo(device, SessionStatus.CONNECTING))
        self._tasks[device.id] = asyncio.create_task(self._resolve_session(device))

    async def _resolve_session(self, device: DeviceInfo):
        try:
            # A remembered identity needs a fresh transport-native discovery object.
            if device.id not in self.devices:
                if self._scanning:
                    await self._scan_complete.wait()
                else:
                    await self.scan()
            if device.id not in self.devices:
                raise RuntimeError("Device not found. Check that it is advertising and try again.")
            await self._run_session(self.devices[device.id])
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self._session(SessionInfo(device, SessionStatus.FAILED, error=str(exc)))
            self.events.error(f"{device.name}: {exc}")
        finally:
            if self._tasks.get(device.id) is asyncio.current_task():
                self._tasks.pop(device.id, None)
                if self.sessions[device.id].status != SessionStatus.FAILED:
                    self._session(SessionInfo(device, SessionStatus.DISCONNECTED))

    async def _run_session(self, device: DeviceInfo):
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        failures = []
        latest = {}
        self._latest_states[device.id] = latest
        self._receivers[device.id] = {}

        def disconnected():
            loop.call_soon_threadsafe(stop.set)

        connection = None
        active = True
        try:
            connection = self.transports[device.transport].create_connection(device, disconnected)
            self._connections[device.id] = connection
            self._command_locks[device.id] = asyncio.Lock()
            await connection.open()
            profiles = [profile for profile in self.profiles if profile.matches(connection)]
            capabilities = frozenset(
                capability for profile in profiles for capability in profile.capabilities
            )
            self._session(
                SessionInfo(
                    device,
                    SessionStatus.CONNECTED,
                    capabilities,
                    tuple(profile.id for profile in profiles),
                    tuple(sorted(connection.services)),
                )
            )

            for profile in profiles:

                def receive(data: bytes, profile=profile):
                    if not active:
                        return
                    try:
                        state = profile.decode(data)
                        old = latest.get(profile.id)
                        if old is None or profile.is_newer(state, old):
                            if profile.diagnose_update is not None:
                                for message in profile.diagnose_update(state, old):
                                    self._diagnostic(device.id, "Warning", message, profile.id)
                            latest[profile.id] = state
                            self._diagnostic(device.id, "State", str(state), profile.id)
                            self.events.state(device.id, profile.id, state)
                            for listener in tuple(self._listeners.get(device.id, ())):
                                listener.on_state(profile.id, state)
                    except Exception as exc:
                        message = f"{profile.title} state error: {exc}"
                        if profile.fatal_state_errors:
                            failures.append(message)
                            stop.set()
                        else:
                            self._diagnostic(device.id, "Error", message, profile.id)

                self._receivers[device.id][profile.id] = receive
                try:
                    if profile.notify:
                        await connection.subscribe(profile.state_channel, receive)
                    receive(await connection.read(profile.state_channel))
                except Exception as exc:
                    if profile.fatal_state_errors:
                        raise
                    self._diagnostic(
                        device.id,
                        "Error",
                        f"{profile.title} subscription/read failed: {exc}",
                        profile.id,
                    )

            await stop.wait()
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            failures.append(str(exc))
        finally:
            active = False
            if connection is not None:
                try:
                    async with asyncio.timeout(10):
                        await connection.close()
                except Exception as exc:
                    failures.append(f"Disconnect failed: {exc}")
            self._connections.pop(device.id, None)
            self._command_locks.pop(device.id, None)
            self._latest_states.pop(device.id, None)
            self._receivers.pop(device.id, None)
            self._tasks.pop(device.id, None)
            error = "; ".join(failures)
            status = SessionStatus.FAILED if error else SessionStatus.DISCONNECTED
            self._session(SessionInfo(device, status, error=error))
            if error:
                self.events.error(f"{device.name}: {error}")

    async def disconnect(self, device_id: str):
        task = self._tasks.get(device_id)
        if task is not None:
            info = self.sessions[device_id]
            if info.status != SessionStatus.DISCONNECTING:
                self._session(replace(info, status=SessionStatus.DISCONNECTING))
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            # A task cancelled before its first step cannot run its finally block.
            if self._tasks.get(device_id) is task:
                self._tasks.pop(device_id, None)
                self._session(
                    SessionInfo(self.sessions[device_id].device, SessionStatus.DISCONNECTED)
                )

    def add_listener(self, device_id, listener):
        self._listeners.setdefault(device_id, set()).add(listener)

    def remove_listener(self, device_id, listener):
        listeners = self._listeners.get(device_id)
        if listeners is not None:
            listeners.discard(listener)
            if not listeners:
                self._listeners.pop(device_id, None)

    def profile_state(self, device_id, profile_id):
        return self._latest_states.get(device_id, {}).get(profile_id)

    def _check_owner(self, device_id, owner):
        claimed = self._command_owners.get(device_id)
        if claimed is not owner:
            raise RuntimeError("An automated operation owns this board; wait for it to finish.")

    async def claim_commands(self, device_id, owner):
        if owner is None:
            raise ValueError("A command claim needs an owner token.")
        if device_id in self._command_owners or self._closing:
            raise RuntimeError("The board is busy or the application is closing.")
        info = self.sessions.get(device_id)
        connection = self._connections.get(device_id)
        lock = self._command_locks.get(device_id)
        if info is None or info.status != SessionStatus.CONNECTED or lock is None:
            raise RuntimeError("The selected board is not connected.")
        self._command_owners[device_id] = owner
        try:
            # Finish an in-flight manual batch before capturing original settings.
            async with lock:
                if (
                    self._connections.get(device_id) is not connection
                    or self.sessions[device_id].status != SessionStatus.CONNECTED
                ):
                    raise RuntimeError("The board disconnected before testing.")
            return connection
        except BaseException:
            self.release_commands(device_id, owner)
            raise

    def release_commands(self, device_id, owner):
        if self._command_owners.get(device_id) is owner:
            self._command_owners.pop(device_id, None)

    async def read_profile(self, device_id, profile_id, connection):
        if (
            self._connections.get(device_id) is not connection
            or self.sessions[device_id].status != SessionStatus.CONNECTED
        ):
            raise RuntimeError("The test connection is no longer active.")
        receive = self._receivers.get(device_id, {}).get(profile_id)
        if receive is None:
            raise RuntimeError("The selected firmware profile is not ready.")
        profile = next(item for item in self.profiles if item.id == profile_id)
        payload = await connection.read(profile.state_channel)
        # A read may finish after disconnect or replacement of this session.
        if (
            self._connections.get(device_id) is not connection
            or self.sessions[device_id].status != SessionStatus.CONNECTED
        ):
            raise RuntimeError("The test connection is no longer active.")
        # Raise decode errors to the caller instead of returning an old cached value.
        state = profile.decode(payload)
        receive(payload)
        cached = self.profile_state(device_id, profile_id)
        return state if cached is None else cached

    async def send_command(self, device_id: str, profile_id: str, payload: bytes, *, owner=None):
        await self.send_commands(device_id, profile_id, (payload,), owner=owner)

    async def send_commands(self, device_id: str, profile_id: str, payloads, *, owner=None):
        """Log device-scoped errors while preserving command failure behavior."""
        try:
            await self._send_commands(device_id, profile_id, payloads, owner=owner)
        except asyncio.CancelledError:
            self._diagnostic(device_id, "Error", "Command batch cancelled.", profile_id)
            raise
        except Exception as exc:
            self._diagnostic(device_id, "Error", f"Command failed: {exc}", profile_id)
            raise

    async def _send_commands(self, device_id: str, profile_id: str, payloads, *, owner=None):
        """Write a group in order without interleaving other commands to this board."""
        self._check_owner(device_id, owner)
        packets = tuple(bytes(payload) for payload in payloads)
        info = self.sessions.get(device_id)
        connection = self._connections.get(device_id)
        lock = self._command_locks.get(device_id)
        if info is None or info.status != SessionStatus.CONNECTED or lock is None:
            raise RuntimeError("The selected board is not connected.")
        if profile_id not in info.profile_ids:
            raise ValueError("This board does not support the selected feature.")
        profile = next(item for item in self.profiles if item.id == profile_id)
        if profile.command_channel is None:
            raise ValueError("This profile does not accept commands.")
        async with lock:
            self._check_owner(device_id, owner)
            for payload in packets:
                if (
                    self._closing
                    or self._connections.get(device_id) is not connection
                    or self.sessions[device_id].status != SessionStatus.CONNECTED
                ):
                    raise RuntimeError("The board disconnected before commands completed.")
                packet = payload[:128].hex(" ")
                if len(payload) > 128:
                    packet += f" ... ({len(payload)} bytes)"
                self._diagnostic(
                    device_id,
                    "Command requested",
                    f"Write [{packet}] to {profile.command_channel}",
                    profile_id,
                )
                await connection.write(profile.command_channel, payload)
                self._diagnostic(
                    device_id,
                    "Command sent",
                    f"Write [{packet}] acknowledged; application is confirmed by reported state.",
                    profile_id,
                )

    async def close(self):
        self._closing = True
        await asyncio.gather(
            *(self.disconnect(device_id) for device_id in list(self._tasks)),
            return_exceptions=True,
        )
