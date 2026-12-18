from nodelink.core.contracts import DeviceProfile
from nodelink.protocols.lumaseq import is_newer_revision
from nodelink.protocols.morse_receive import COMMAND_UUID, SERVICE_UUID, STATE_UUID, ReceiveResult

PROFILE = DeviceProfile(
    id="morse_receive",
    title="Morse receive",
    service=SERVICE_UUID,
    state_channel=STATE_UUID,
    command_channel=COMMAND_UUID,
    capabilities=frozenset({"morse_receive"}),
    decode=ReceiveResult.from_bytes,
    is_newer=lambda new, old: is_newer_revision(new.revision, old.revision),
    fatal_state_errors=False,
)
