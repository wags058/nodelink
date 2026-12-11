"""Transport-independent device and firmware-profile contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Protocol


class SessionStatus(str, Enum):
    CONNECTING = "Connecting"
    CONNECTED = "Connected"
    DISCONNECTING = "Disconnecting"
    DISCONNECTED = "Disconnected"
    FAILED = "Failed"


@dataclass(frozen=True)
class DeviceInfo:
    id: str
    name: str
    address: str
    transport: str


@dataclass(frozen=True)
class SessionInfo:
    device: DeviceInfo
    status: SessionStatus
    capabilities: frozenset[str] = field(default_factory=frozenset)
    profile_ids: tuple[str, ...] = ()
    services: tuple[str, ...] = ()
    error: str = ""


class Connection(Protocol):
    @property
    def is_connected(self) -> bool: ...
    @property
    def services(self) -> frozenset[str]: ...
    @property
    def channels(self) -> frozenset[str]: ...
    async def open(self) -> None: ...
    async def close(self) -> None: ...
    async def read(self, channel: str) -> bytes: ...
    async def subscribe(self, channel: str, callback: Callable[[bytes], None]) -> None: ...
    async def write(self, channel: str, payload: bytes) -> None: ...


class Transport(Protocol):
    async def discover(self) -> list[DeviceInfo]: ...
    def create_connection(
        self, device: DeviceInfo, disconnected: Callable[[], None]
    ) -> Connection: ...


@dataclass(frozen=True)
class TransportDefinition:
    id: str
    factory: Callable[[], Transport]


@dataclass(frozen=True)
class DeviceProfile:
    id: str
    title: str
    service: str
    state_channel: str
    command_channel: str | None
    capabilities: frozenset[str]
    decode: Callable[[bytes], object]
    is_newer: Callable[[object, object], bool]
    fatal_state_errors: bool = True
    diagnose_update: Callable[[object, object | None], tuple[str, ...]] | None = None

    notify: bool = True

    def matches(self, connection: Connection) -> bool:
        required = {self.state_channel}
        if self.command_channel is not None:
            required.add(self.command_channel)
        return (
            self.service in connection.services
            and required <= connection.channels
        )
