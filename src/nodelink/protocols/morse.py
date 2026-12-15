"""Morse streaming protocol: bounded BLE packets, no message-size field or cap."""
from dataclasses import dataclass
from enum import IntEnum
import struct
import unicodedata

from nodelink.protocols.lumaseq import is_newer_revision

SERVICE_UUID = "8e7b0005-6c3a-4d2f-9b51-2e8f0a6c4d90"
COMMAND_UUID = "8e7b0006-6c3a-4d2f-9b51-2e8f0a6c4d90"
STATE_UUID = "8e7b0007-6c3a-4d2f-9b51-2e8f0a6c4d90"
PLAYBACK_UUID = "8e7b0008-6c3a-4d2f-9b51-2e8f0a6c4d90"
CHUNK_SIZE = 15
CAPACITY = 64
UINT32_MASK = 0xffffffff
MORSE_CODES = {
    "0": "-----",
    "1": ".----",
    "2": "..---",
    "3": "...--",
    "4": "....-",
    "5": ".....",
    "6": "-....",
    "7": "--...",
    "8": "---..",
    "9": "----.",
    "A": ".-",
    "B": "-...",
    "C": "-.-.",
    "D": "-..",
    "E": ".",
    "F": "..-.",
    "G": "--.",
    "H": "....",
    "I": "..",
    "J": ".---",
    "K": "-.-",
    "L": ".-..",
    "M": "--",
    "N": "-.",
    "O": "---",
    "P": ".--.",
    "Q": "--.-",
    "R": ".-.",
    "S": "...",
    "T": "-",
    "U": "..-",
    "V": "...-",
    "W": ".--",
    "X": "-..-",
    "Y": "-.--",
    "Z": "--..",
    ".": ".-.-.-",
    ",": "--..--",
    "?": "..--..",
    "'": ".----.",
    "!": "-.-.--",
    "/": "-..-.",
    "(": "-.--.",
    ")": "-.--.-",
    "&": ".-...",
    ":": "---...",
    ";": "-.-.-.",
    "=": "-...-",
    "+": ".-.-.",
    "-": "-....-",
    "_": "..--.-",
    "\"": ".-..-.",
    "$": "...-..-",
    "@": ".--.-.",
}
SUPPORTED = frozenset(MORSE_CODES)


class Status(IntEnum):
    IDLE = 0
    PLAYING = 1
    WAITING = 2
    COMPLETE = 3
    STOPPED = 4
    ERROR = 5


@dataclass(frozen=True)
class MorseState:
    status: Status
    mask: int
    free: int
    run_id: int
    accepted: int
    completed: int
    revision: int

    @classmethod
    def from_bytes(cls, payload):
        if len(payload) != 20:
            raise ValueError("Morse state must contain 20 bytes.")
        version, status, mask, free, run_id, accepted, completed, revision = struct.unpack(
            "<BBBBIIII", payload)
        if version != 1 or mask not in (0, 1, 4) or free > CAPACITY:
            raise ValueError("Unsupported or invalid Morse state.")
        if ((accepted - completed) & UINT32_MASK) > CAPACITY + 1:
            raise ValueError("Invalid Morse progress counters.")
        return cls(Status(status), mask, free, run_id, accepted, completed, revision)

    @property
    def active(self):
        return self.status in (Status.PLAYING, Status.WAITING)


@dataclass(frozen=True)
class MorsePlayback:
    status: Status
    mask: int
    symbol: int
    run_id: int
    character: int
    revision: int

    @classmethod
    def from_bytes(cls, payload):
        if len(payload) != 16:
            raise ValueError("Morse playback position must contain 16 bytes.")
        version, status, mask, symbol, run_id, character, revision = struct.unpack(
            "<BBBBIII", payload)
        if version != 1 or mask not in (0, 1, 4) or symbol > 6:
            raise ValueError("Invalid Morse playback position.")
        return cls(Status(status), mask, symbol, run_id, character, revision)


@dataclass(frozen=True)
class MorsePreview:
    text: str
    letters: tuple[tuple[int, str] | None, ...]

    def symbol_range(self, character, symbol, mask):
        if not 0 <= character < len(self.letters) or mask not in (1, 4):
            return None
        letter = self.letters[character]
        if letter is None:
            return None
        start, code = letter
        if not 0 <= symbol < len(code) or code[symbol] != ("-" if mask == 1 else "."):
            return None
        return start + symbol, start + symbol + 1


def iter_symbols(text):
    """Normalize accents/case; unsupported characters form word boundaries."""
    previous_space = True
    for character in text:
        for symbol in unicodedata.normalize("NFKD", character).upper():
            if unicodedata.combining(symbol):
                continue
            if symbol in SUPPORTED:
                yield symbol
                previous_space = False
            elif not previous_space:
                yield " "
                previous_space = True


def build_morse_preview(text):
    """Index normalized characters once; position reports then map in constant time."""
    tokens, letters = [], []
    offset = 0
    for symbol in iter_symbols(text):
        if tokens:
            offset += 1
        token = "/" if symbol == " " else MORSE_CODES[symbol]
        letters.append(None if symbol == " " else (offset, token))
        tokens.append(token)
        offset += len(token)
    return MorsePreview(" ".join(tokens).rstrip(" /"), tuple(letters))


def morse_preview(text):
    """Use exactly the same normalization and supported alphabet as transmission."""
    return build_morse_preview(text).text


def iter_chunks(text):
    chunk = bytearray()
    for symbol in iter_symbols(text):
        chunk.append(ord(symbol))
        if len(chunk) == CHUNK_SIZE:
            yield bytes(chunk)
            chunk.clear()
    if chunk:
        yield bytes(chunk)


def start_packet(run_id, unit_ms):
    if not 1 <= run_id <= UINT32_MASK or not 50 <= unit_ms <= 1000:
        raise ValueError("Invalid Morse session or dot duration.")
    return struct.pack("<BIH", 1, run_id, unit_ms)


def data_packet(run_id, data):
    if not 1 <= len(data) <= CHUNK_SIZE or any(
            byte != 32 and chr(byte) not in SUPPORTED for byte in data):
        raise ValueError("Invalid Morse chunk.")
    return struct.pack("<BI", 2, run_id) + data


def stop_packet(run_id):
    return struct.pack("<BI", 3, run_id)


def finish_packet(run_id):
    return struct.pack("<BI", 4, run_id)
