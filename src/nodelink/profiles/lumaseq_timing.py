"""Optional LED timing stream; legacy LumaSeq controls remain independent."""

from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.lumaseq import SERVICE_UUID
from nodelink.protocols.lumaseq_timing import (
    TIMING_UUID,
    LedTiming,
    diagnose_timing,
    newer_timing,
)

PROFILE = DeviceProfile(
    id="lumaseq.timing",
    title="LumaSeq LED timing",
    service=SERVICE_UUID,
    state_channel=TIMING_UUID,
    command_channel=None,
    capabilities=frozenset({"lumaseq.timing"}),
    decode=LedTiming.from_bytes,
    is_newer=newer_timing,
    fatal_state_errors=False,
    diagnose_update=diagnose_timing,
)
