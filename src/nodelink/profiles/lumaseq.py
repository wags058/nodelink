from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.lumaseq import (
    COMMAND_UUID,
    SERVICE_UUID,
    STATE_UUID,
    SequencerState,
    is_newer_revision,
)

PROFILE = DeviceProfile(
    id="lumaseq",
    title="LumaSeq",
    service=SERVICE_UUID,
    state_channel=STATE_UUID,
    command_channel=COMMAND_UUID,
    capabilities=frozenset({"lumaseq.state", "lumaseq.commands"}),
    decode=SequencerState.from_bytes,
    is_newer=lambda new, old: is_newer_revision(new.revision, old.revision),
)
