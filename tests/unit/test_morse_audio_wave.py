import io
import wave
from array import array

import pytest

from nodelink.ui.morse_audio import sound_wave


@pytest.mark.parametrize("kind, frames", [("press", 1200), ("release", 1200), ("tone", 4800)])
def test_generated_sounds_are_valid_bounded_pcm(kind, frames):
    with wave.open(io.BytesIO(sound_wave(kind)), "rb") as sound:
        assert sound.getnchannels() == 1
        assert sound.getsampwidth() == 2
        assert sound.getframerate() == 48000
        assert sound.getnframes() == frames
        samples = array("h", sound.readframes(frames))
    assert len(samples) == frames and any(samples)
    assert max(abs(sample) for sample in samples) < 32767


def test_beep_is_a_continuous_600_hz_loop_and_clicks_are_distinct():
    with wave.open(io.BytesIO(sound_wave("tone")), "rb") as sound:
        samples = array("h", sound.readframes(sound.getnframes()))
    crossings = sum(first <= 0 < second for first, second in zip(samples, samples[1:]))
    assert 59 <= crossings <= 61
    assert sound_wave("press") != sound_wave("release")


@pytest.mark.parametrize("kind", ["press", "release"])
def test_mechanical_impacts_are_repeatable_and_decay_to_silence(kind):
    data = sound_wave(kind)
    assert data == sound_wave(kind)
    with wave.open(io.BytesIO(data), "rb") as sound:
        samples = array("h", sound.readframes(sound.getnframes()))
    attack_energy = sum(value * value for value in samples[:480]) / 480
    tail_energy = sum(value * value for value in samples[-240:]) / 240
    assert attack_energy > 0
    assert tail_energy < attack_energy * 0.04
    assert abs(samples[0]) < 2 and abs(samples[-1]) < 20
