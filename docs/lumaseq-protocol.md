# LumaSeq BLE contract

This documents the current firmware interface supported by NodeLink.

| Item | UUID |
| --- | --- |
| Service | `8e7b0001-6c3a-4d2f-9b51-2e8f0a6c4d90` |
| Command characteristic | `8e7b0002-6c3a-4d2f-9b51-2e8f0a6c4d90` |
| State characteristic | `8e7b0003-6c3a-4d2f-9b51-2e8f0a6c4d90` |
| Optional LED timing characteristic | `8e7b0004-6c3a-4d2f-9b51-2e8f0a6c4d90` |

## Commands

Write with response. Packets are exactly three bytes: operation (uint8) followed
by value (little-endian uint16). Success means validated and queued; state feedback
confirms the applied settings.

| Operation | Value |
| --- | --- |
| 1: select mode | 0 = Chase, 1 = Alternating pairs |
| 2: set running | 0 = Stop, 1 = Start |
| 3: set interval | 100 through 1000 ms, in 100 ms increments |

Unknown operations, invalid values, and incorrect lengths are rejected.

## State

Read and notify. Packets are exactly eight bytes:

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Mode: 0 = Chase, 1 = Alternating pairs |
| 1 | 1 | Running: 0 or 1 |
| 2 | 2 | Interval in ms, little-endian uint16 |
| 4 | 4 | Settings revision, little-endian uint32 |

Revisions increase when settings change, not on every LED step. Unchanged settings
do not increase the revision. Revisions wrap modulo 2^32 and reset on board reset.
A new connection starts a fresh revision comparison context.

Subscribe before reading the initial snapshot. Use uncached Windows service discovery
and reads while developing firmware, since the GATT layout can change between builds.

## LED timing v1 (optional)

Read and notify. Existing command and eight-byte settings formats are unchanged.
Timing packets are exactly 16 bytes, within the default ATT payload:

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | Version: 1 |
| 1 | 1 | Flags: bit 0 = running; bits 1-7 must be zero |
| 2 | 1 | LED mask: bits 0-3 correspond to LED0-LED3 |
| 3 | 1 | Reserved: zero |
| 4 | 4 | Report sequence, little-endian uint32 |
| 8 | 8 | GPIO completion uptime in ms, little-endian uint64 |

For v1 Chase/Pairs, running is true exactly when the mask is nonzero. Capture
follows a successful complete mask write, including Stop/all-off. Unchanged
commands and speed-only updates do not create synthetic LED transitions.
Sequence increases on every captured output update, including when unsubscribed,
and wraps modulo 2^32. Equal timestamps are valid within one millisecond.
A board reset resets sequence/uptime; reconnect starts a fresh comparison.

Firmware caches the latest report for reads. Subscribing schedules that snapshot
and then ordered updates. No queue is filled when unsubscribed. The 32-report
queue evicts oldest unsent entries on overflow. Temporary BLE resource errors
retry without blocking GPIO updates. There is no stopped-state heartbeat.

NodeLink subscribes before reading, filters duplicate/older sequences, and
rejects an advancing sequence with backwards uptime. Invalid optional timing data
and subscription/read failures appear in Diagnostics without closing controls.
If the channel is advertised, the UI waits for valid timing; only firmware with
no timing channel uses the estimated preview.

The graph draws known intervals between consecutive reports, leaving missing
intervals blank. The measured trace ends at the latest source timestamp.
A separate display clock scrolls the viewport smoothly at a 60 FPS target;
it does not create board samples or extrapolate signal levels. The latest
reported point can sit behind NOW until the next real report arrives. A running source becomes stale after max(1.5 s, three configured
intervals) without an accepted sample. Stopped reports do not time out.
Uptime records software GPIO completion, not per-pin electrical timing, and does
not by itself measure end-to-end latency.
