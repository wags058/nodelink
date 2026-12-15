from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.morse import (
    COMMAND_UUID, SERVICE_UUID, STATE_UUID, MorseState, is_newer_revision,
)

PROFILE = DeviceProfile(
    id="morse", title="Morse code", service=SERVICE_UUID,
    state_channel=STATE_UUID, command_channel=COMMAND_UUID,
    capabilities=frozenset({"morse"}),
    decode=MorseState.from_bytes,
    is_newer=lambda new, old: is_newer_revision(new.revision, old.revision),
    fatal_state_errors=False,
)
