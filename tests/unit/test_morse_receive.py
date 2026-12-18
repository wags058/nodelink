import math
import struct
from types import SimpleNamespace

import pytest
from PySide6.QtMultimedia import QAudioFormat

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionStatus
from nodelink.features.morse_receive import MorseReceivePanel
from nodelink.protocols.morse_receive import ReceiveResult, packets
from nodelink.ui.morse_microphone import Microphone


def test_upload_fits_default_att_mtu_and_preserves_envelope():
    data = bytes(range(64))
    upload = packets(65535, data)
    assert len(upload) == 6
    assert all(len(packet) <= 20 for packet in upload)
    assert upload[0] == struct.pack("<BH", 1, 65535)
    assert [p[3] for p in upload[1:-1]] == [0, 16, 32, 48]
    assert b"".join(p[4:] for p in upload[1:-1]) == data
    assert upload[-1] == struct.pack("<BH", 3, 65535)
    with pytest.raises(ValueError):
        packets(1, b"bad")


def test_result_validation_and_discovery():
    payload = struct.pack("<BBBBHHIII", 1, 1, ord("S"), 90, 7, 1, 3, 120, 999)
    assert ReceiveResult.from_bytes(payload).character == "S"
    for bad in [payload[:-1], bytes([2]) + payload[1:], payload[:2] + b"?" + payload[3:]]:
        with pytest.raises(ValueError):
            ReceiveResult.from_bytes(bad)
    _, profiles, features = load_extensions()
    assert "morse_receive" in {p.id for p in profiles}
    assert "morse_receive" in {f.id for f in features}


@pytest.mark.parametrize("wpm", [7, 8, 10, 12, 15])
def test_framing_keeps_dashes_together_and_finds_words(qapp, wpm):
    mic = Microphone()
    mic.wpm = wpm
    captured, errors = [], []
    mic.frame.connect(lambda data, word: captured.append((data, word)))
    mic.error.connect(errors.append)
    # Continuous fractional timing tests sample rounding rather than rounding each dot.
    segments = [(0.0, 5)]
    for char_index in range(3):
        # Five dashes: the longest supported digit, with intra-character gaps.
        for element in range(5):
            segments.append((0.8, 3))
            if element < 4:
                segments.append((0.0, 1))
        segments.append((0.0, 7 if char_index == 1 else 3))
    segments.append((0.0, 8))
    elapsed, emitted = 0.0, 0
    for value, units in segments:
        elapsed += units * 19.2 / wpm
        end = round(elapsed)
        for _ in range(end - emitted):
            mic.accept(value)
        emitted = end
    assert not errors
    assert len(captured) == 3
    assert [word for _, word in captured] == [True, False, True]
    assert all(len(data) == 64 for data, _ in captured)


def test_actual_pcm_tone_rejects_off_frequency_audio(qapp):
    mic = Microphone()
    fmt = QAudioFormat()
    fmt.setSampleRate(16000)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)

    def tone(hz):
        return struct.pack(
            "<1000h", *(round(8000 * math.sin(2 * math.pi * hz * i / 16000)) for i in range(1000))
        )

    assert mic._envelope(tone(600), fmt) > 0.7
    assert mic._envelope(tone(1300), fmt) < 0.22
    assert mic._envelope(bytes(2000), fmt) == 0


class Context:
    def __init__(self):
        self.sent = []

    def send_command(self, profile, payload):
        self.sent.append((profile, payload))

    def send_commands(self, profile, payloads):
        self.sent.extend((profile, payload) for payload in payloads)


def test_panel_only_displays_matching_board_result_and_clears_on_disconnect(qapp):
    context = Context()
    panel = MorseReceivePanel(context)
    panel.on_session(
        SimpleNamespace(status=SessionStatus.CONNECTED, capabilities={"morse_receive"})
    )
    panel._frame(bytes(range(64)), False)
    seq, checksum, _ = panel.pending
    wrong = ReceiveResult(1, "X", 90, seq, 1, 1, 500, checksum ^ 1)
    panel.on_state("morse_receive", wrong)
    assert panel.text.toPlainText() == ""
    assert panel.pending is not None
    right = ReceiveResult(1, "S", 90, seq, 1, 2, 500, checksum)
    panel.on_state("morse_receive", right)
    assert panel.text.toPlainText() == "S"
    assert panel.pending is None
    panel._frame(bytes(64), True)
    seq, checksum, _ = panel.pending
    panel.on_state("morse_receive", ReceiveResult(1, "O", 90, seq, 1, 3, 500, checksum))
    assert panel.text.toPlainText() == "S O"
    panel._frame(bytes(64), False)
    panel.on_session(SimpleNamespace(status=SessionStatus.DISCONNECTED, capabilities=set()))
    assert panel.pending is None and panel.queue == []
    assert not panel.timer.isActive()
    panel.close()


def test_receiver_uuids_do_not_overlap_existing_profiles():
    _, profiles, _ = load_extensions()
    receiver = next(p for p in profiles if p.id == "morse_receive")
    own = {receiver.service, receiver.command_channel, receiver.state_channel}
    for other in profiles:
        if other.id != receiver.id:
            assert own.isdisjoint({other.service, other.command_channel, other.state_channel})
