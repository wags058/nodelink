"""Optional device telemetry; sensor failures never disable manual board controls."""

from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.board_monitor import MONITOR_UUID, SERVICE_UUID, BoardSample, newer_sample

PROFILE = DeviceProfile(
    id="board.monitor",
    title="Board monitor",
    service=SERVICE_UUID,
    state_channel=MONITOR_UUID,
    command_channel=None,
    capabilities=frozenset({"board.monitor"}),
    decode=BoardSample.from_bytes,
    is_newer=newer_sample,
    fatal_state_errors=False,
)
