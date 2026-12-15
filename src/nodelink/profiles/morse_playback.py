"""Optional board-reported Morse symbol position; v1 boards still work."""
from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.morse import (
    SERVICE_UUID, PLAYBACK_UUID, MorsePlayback, is_newer_revision,
)

PROFILE = DeviceProfile(
    id="morse.playback", title="Morse playback", service=SERVICE_UUID,
    state_channel=PLAYBACK_UUID, command_channel=None,
    capabilities=frozenset({"morse.playback"}),
    decode=MorsePlayback.from_bytes,
    is_newer=lambda new, old: is_newer_revision(new.revision, old.revision),
    fatal_state_errors=False,
)
