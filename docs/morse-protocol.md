# Morse code over BLE

The Morse code tab appears when a connected board exposes the optional Morse
service. Start pauses the sequencer; LED0 displays dashes and LED2 displays dots.
Other LEDs stay off. A dot is one unit; dash three; gaps between symbols, letters,
and words are one, three, and seven units. Default dot duration is 150 ms,
selectable from 50 to 1000 ms.

The live Morse preview shows the normalized message as dots and dashes before
sending. Spaces separate letters; / separates words. Playback speed is measured
in milliseconds per dot: lower values are faster; a dash lasts three dots.

Enter a message and choose Send message. Stop clears queued symbols and turns
the lights off. A physical sequencer button or sequencer command cancels Morse
and takes control of the LEDs. A BLE disconnect cancels Morse. Reconnecting
never resumes a partially transmitted message. Normal LumaSeq playback is not
automatically restarted after Morse.

There is no application-defined message-length limit. The Qt editor and host
memory still impose practical limits. NodeLink keeps the message on the host,
normalizes and streams it in 15-byte chunks, and sends only when the MCU reports
enough buffer capacity. The board stores a 64-character ring plus the current
symbol; it never allocates the entire message. Do not pre-send the entire message
as one BLE write. Keep NodeLink connected until completion. Link stalls may
introduce pauses between characters; LED pulse timing is generated on the MCU.

Letters are uppercased and Unicode accents decomposed; ASCII letters, digits,
and . , ? ' ! / ( ) & : ; = + - _ " $ @ have Morse representations.
Unsupported characters become word boundaries. Adjacent whitespace collapses
to a single space. The UI accepts any text; text with no encodable content
reports an error rather than claiming successful playback.

## GATT contract

All UUIDs end with -6c3a-4d2f-9b51-2e8f0a6c4d90:

| UUID prefix | Purpose | Access |
| --- | --- | --- |
| 8e7b0005 | Morse service | Service |
| 8e7b0006 | Commands | Write with response |
| 8e7b0007 | State, 20 bytes | Read / notify |

Commands begin with operation uint8 and a little-endian uint32 run ID.
Run IDs must be nonzero, except STOP with run ID zero stops any current run.
START (1) appends a little-endian uint16 dot duration; DATA (2) appends
1-15 ASCII characters; STOP (3) and FINISH (4) have no additional payload.
FINISH marks the end of input and drains the buffer. All packets fit the
default 20-byte ATT payload. A write response confirms queue admission,
not playback; NodeLink checks the subsequent board state before advancing.

| State byte(s) | Value |
| --- | --- |
| 0 | Protocol version 1 |
| 1 | Idle 0, playing 1, waiting for input 2, complete 3, stopped 4, error 5 |
| 2 | LED mask: 0 off, 1 dash / LED0, 4 dot / LED2 |
| 3 | Free characters in the ring, 0-64 |
| 4-7 | Run ID, LE32 |
| 8-11 | Accepted characters, LE32 |
| 12-15 | Completed characters including spaces, LE32 |
| 16-19 | State revision, LE32 |

Counters and revision wrap modulo 2^32. NodeLink tracks cumulative progress with
host integers, so wrapping does not set a message-length cap. It retains the
board's exclusive command claim until playback, cancellation, or cleanup ends.
A missing acknowledgement, stalled progress, invalid state, or write failure
is reported as an error; errors attempt to stop the board before releasing it.
Notifications are status snapshots, not a lossless edge trace. Existing LED
timing telemetry records successful GPIO updates independently.

## Validation

NodeLink tests cover normalization, more than 100,000 input characters,
packet sizes, buffer backpressure, cancellation, write failures, device
isolation, and GUI state. The firmware host test checks SOS pulse durations,
word gaps, stop, input validation, bounded capacity, a 10,000-character stream,
and counter wrapping. A complete SDK build checks Zephyr/GATT integration.
These checks do not substitute for observing physical LEDs after flashing.

## Optional live playback position

Characteristic 8e7b0008 (same UUID suffix and service) adds read/notify playback
position without changing the original 20-byte state packet. Its 16-byte v1
payload is version, status, LED mask, zero-based symbol index (four uint8 fields),
then run ID, normalized character index, and revision (three LE32 fields).
During a lit symbol, the character index equals the completed-character count;
spaces count as normalized characters too. Symbol indices run from 0 to 6.

NodeLink binds reports to the sent message's run ID, highlights its current
letter group and individual dot/dash, and scrolls that symbol into view.
LED indicators and preview use the same position report. Highlights clear
during gaps, at Stop/completion, on disconnect, and when editing text.
Missing intermediate reports do not shift the cursor: each report identifies
its own character and symbol. Reports describe the latest received board state;
BLE delivery latency is not an electrical synchronization guarantee.
Older firmware without this optional characteristic retains its static preview
and board-reported LED indicators.

## Optional computer sound

Sound starts off. Enable Sound to hear mechanical key-down/key-up clicks, or
choose Beep for a sustained 600 Hz tone while an LED is lit. Volume controls
NodeLink's sound level; playback uses the computer's default audio output.
Sounds are generated locally and require no additional packages or firmware.

Audio follows the same board reports as the preview and LED indicators, so BLE
and computer audio latency can introduce a delay. Duplicate reports do not
retrigger a sound. Stop, completion, errors, disconnect, and leaving the Morse
tab silence playback. A watchdog silences a held tone if its off report is lost.
Returning to the tab waits for a fresh board report rather than replaying old
symbols. Older firmware falls back to its LED state reports.
