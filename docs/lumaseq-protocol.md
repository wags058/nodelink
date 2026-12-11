# LumaSeq BLE contract

This documents the current firmware interface supported by NodeLink.

| Item | UUID |
| --- | --- |
| Service | `8e7b0001-6c3a-4d2f-9b51-2e8f0a6c4d90` |
| Command characteristic | `8e7b0002-6c3a-4d2f-9b51-2e8f0a6c4d90` |
| State characteristic | `8e7b0003-6c3a-4d2f-9b51-2e8f0a6c4d90` |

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
