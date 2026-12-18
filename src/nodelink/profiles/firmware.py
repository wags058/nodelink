"""Read-only firmware identity used to validate update compatibility."""

import json
from dataclasses import dataclass

from nodelink.core.contracts import DeviceProfile
from nodelink.firmware.package import INFO_CHANNEL, INFO_SERVICE, version_tuple


@dataclass(frozen=True)
class FirmwareInfo:
    application: str
    board: str
    version: str


def decode(data):
    value = json.loads(data)
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Invalid firmware identity.")
    fields = [value.get(k) for k in ("application", "board", "version")]
    if any(not isinstance(v, str) or not v or len(v) > 100 for v in fields):
        raise ValueError("Invalid firmware identity fields.")
    version_tuple(fields[2])
    return FirmwareInfo(*fields)


PROFILE = DeviceProfile(
    id="firmware.info",
    title="Firmware",
    service=INFO_SERVICE,
    state_channel=INFO_CHANNEL,
    command_channel=None,
    capabilities=frozenset({"firmware.info"}),
    decode=decode,
    is_newer=lambda new, old: new != old,
    fatal_state_errors=False,
    notify=False,
)
