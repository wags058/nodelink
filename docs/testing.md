# Testing strategy

## NodeLink software tests

Run from the NodeLink repository:

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q
```

- `tests/unit/`: protocol validation, plugin discovery, independent board sessions,
  stale-state filtering, command targeting, failures, and connection cancellation.
- `tests/gui/`: Qt widgets, button routing, capability-based tabs, board isolation,
  dropdown selection, sidebar/tab navigation, saved-device reconnects, one-window
  ownership, single-instance activation, and the Qt/background-worker bridge
  with simulated boards. Navigation checks click the sidebar's add-device button,
  scan/connect another board, and return to an already-selected board.

- Saved-device tests include discovery failure/retry and cancellation; repeated
  disconnect requests must wait for cleanup instead of interrupting it.
- Qt GUI tests use the offscreen platform and need no physical board.
- Hardware-marked tests are skipped unless explicitly enabled.

## NodeLink hardware integration tests

Keep the selected board powered and advertising, and close other apps that hold
its BLE connection. Leave its buttons alone during these automated checks.

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q -m hardware --run-hardware --device YOUR_BOARD_ADDRESS
```

The address is mandatory. Tests do not select the first nearby board.

The LumaSeq hardware checks verify real reads, subscription notifications, rejection
of an invalid command, reconnect state, and state reaching the actual Qt window.
They do not intentionally change pattern settings and do not flash firmware.

Add profile-specific hardware tests as new firmware capabilities are introduced.
Tests that change settings should restore them in a finally block. Multi-board
hardware tests must explicitly identify every participating board.

## Firmware unit tests remain in LumaSeq

Firmware algorithms belong to the firmware repository and retain their Zephyr
Ztest suite at `C:\git_projects\lumaseq\tests\sequencer`. NodeLink protocol and
hardware tests complement those tests; they do not replace them.

Using the existing nRF Connect SDK terminal and build configurations:

```powershell
west build -d C:\git_projects\lumaseq\tests\sequencer\build
west flash -d C:\git_projects\lumaseq\tests\sequencer\build --dev-id YOUR_PROBE_ID
```

Read the test output on the board's serial terminal. Restore the main firmware
before launching NodeLink:

```powershell
west build -d C:\git_projects\lumaseq\build
west flash -d C:\git_projects\lumaseq\build --dev-id YOUR_PROBE_ID
```

These west commands require the Nordic SDK/toolchain environment, not NodeLink's
Python environment. The nRF Connect VS Code extension can also build and flash
those existing configurations.

For another MCU, its firmware repository should own its native unit tests and
build/flash tooling. NodeLink can exercise its public interface through a matching
profile and explicitly selected hardware tests.

## Later automation

Ordinary software tests can run on Windows CI with `uv sync --locked` followed by
`uv run pytest -q`. Physical-board jobs belong on a configured self-hosted runner
with an explicit device inventory. Flashing should be a separate, intentional step.