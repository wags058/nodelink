# Testing strategy

## NodeLink software tests

The sidebar **Automated tests** page runs the same pytest suites from the GUI.
Choose **All tests**, **Unit tests**, **GUI tests**, or **Hardware tests**, then
click **Run suite**. Unit and GUI runs need no connected board; GUI tests execute
offscreen in a separate process. Results, failure details, and live pytest output
appear below the controls, with CSV export after completion. Hardware is skipped
in All unless explicitly included with an exact board address. Disconnect
NodeLink's boards before a hardware run so pytest can open its own BLE connection.
Cancel interrupts the child pytest process and allows cleanup before a bounded
force-stop. No test results survive an app restart unless exported.


Run from the NodeLink repository:

```powershell
cd C:\git_projects\nodelink
uv run pytest tests
```

Use **uv run pytest tests** from the repository root as the normal test command.
uv selects the project environment with NodeLink and its dev dependencies.
To use **pytest tests** directly in PowerShell, activate the environment first:

    .\.venv\Scripts\Activate.ps1
    pytest tests

Running a global pytest executable without activation does not select the
project environment. The explicit .venv Python command also remains valid.

- `tests/unit/`: protocol validation, plugin discovery, independent board sessions,
  stale-state filtering, command targeting, failures, and connection cancellation.
- `tests/gui/`: Qt widgets, button routing, capability-based tabs, board isolation,
  dropdown selection, sidebar/tab navigation, saved-device reconnects, one-window
  ownership, single-instance activation, and the Qt/background-worker bridge
  with simulated boards. Navigation checks click the sidebar's add-device button,
  scan/connect another board, and return to an already-selected board.

- LumaSeq control checks cover exact command packets, invalid inputs, targeting
  one board, disabled/read-only controls, notification updates without command
  echoes, staged selections that send nothing before Start, preservation of pending
  choices during notifications, ordered Start packets, fresh state on reconnect,
  and write errors without optimistic state.
- Timing-preview tests verify both LED mask sequences and wraparound, elapsed-time
  progression, stop/resume, phase reanchoring, independent board clocks, rendering,
  hidden/stopped timer shutdown, and preview isolation from pending selections.
  History checks cover an empty start, elapsed-only segments, preservation across
  mode/interval changes, fixed-window eviction, left-edge levels, held Stop/resume,
  and bounded reconstruction after long-hidden gaps.
- Saved-device tests include discovery failure/retry and cancellation; repeated
  disconnect requests must wait for cleanup instead of interrupting it.
- Diagnostic tests cover bounded per-board history, UTC/CSV quoting, stale-state
  suppression, request versus acknowledgment logging, failed batches, connection
  failures, GUI-thread delivery, pause/resume, clear isolation, offline access,
  reconnect history, export cancellation/errors/snapshot timing, and both themes.
- Qt GUI tests use the offscreen platform and need no physical board.
- Reported-timing tests cover packet validation, 64-bit uptime, sequence rollover,
  delayed delivery, missing-data gaps, stale indicators, bounded history, legacy
  fallback, hidden tabs, reconnect resets, initial read/notify races, optional stream
  failure isolation, and delivery through the real Qt worker bridge.
- Automated-suite tests use reactive simulated boards to exercise Start/Stop,
  both modes, all three default test speeds, per-step tolerance boundaries, incorrect
  start phase/order, missing data, no-data timeouts, per-device command ownership,
  in-flight manual batches, concurrent board runs, cancellation, transport errors,
  failed restoration, connection replacement, CSV export, and suite shutdown.
  These backend checks support the opt-in pytest hardware suite; there is no
  separate board-timing GUI workflow.
- Project-runner tests launch real child processes against small fixture projects,
  covering suite arguments, hardware opt-in/connection ownership, pass/fail/skip
  reports, collection errors, CSV, cancellation with finally cleanup, reruns, and
  window shutdown.
- Hardware-marked tests are skipped unless explicitly enabled.

## NodeLink hardware integration tests

Keep the selected board powered and advertising, and close other apps that hold
its BLE connection. Leave its buttons alone during these automated checks.

```powershell
cd C:\git_projects\nodelink
& ".\.venv\Scripts\python.exe" -m pytest -q -m hardware --run-hardware --device YOUR_BOARD_ADDRESS
```

The address is mandatory. Tests do not select the first nearby board.

The LumaSeq hardware checks verify real reads, subscription notifications, rejection
of an invalid command, reconnect state, and state reaching the actual Qt window.
The GUI control test stages mode/speed selections while stopped and while running.
It checks that no writes occur before Start, then verifies the mode/interval/start
write order, repeated Start, disconnect/reconnect, and retained settings. It also
checks that the preview consumes the applied state and clears on disconnect. It restores the
original mode, interval, and running setting in a finally block. It does not
restore the exact LED phase, and none of these tests flash firmware.
The other existing hardware tests do not intentionally change pattern settings.
The optional timing test reads and subscribes without changing playback; it skips
legacy firmware. It checks packet validity and snapshot ordering, not electrical
timing accuracy or BLE latency.

The full automated-suite hardware test intentionally cycles the explicitly
selected board through playback, patterns, and speeds, then verifies restoration.
It uses the verification backend with a +/-20 ms tolerance. Legacy firmware is
skipped. To run only that check:

    .\.venv\Scripts\python.exe -m pytest -q tests/hardware/test_automated_suite_live.py --run-hardware --device YOUR_BOARD_ADDRESS

The pytest results appear in the Automated tests table and can be exported as CSV.
No hardware test selects an arbitrary nearby device or flashes firmware.

Add profile-specific hardware tests as new firmware capabilities are introduced.
Tests that change settings should restore them in a finally block. Multi-board
hardware tests must explicitly identify every participating board.

## Firmware unit tests remain in LumaSeq

Firmware algorithms belong to the firmware repository and retain their Zephyr
Ztest suite at `C:\git_projects\lumaseq\tests\sequencer`. NodeLink protocol and
hardware tests complement those tests; they do not replace them.

Using the existing nRF Connect SDK terminal and build configurations:

```powershell
cd C:\git_projects\lumaseq
west build -d C:\git_projects\lumaseq\tests\sequencer\build
west flash -d C:\git_projects\lumaseq\tests\sequencer\build --dev-id YOUR_PROBE_ID
```

Read the test output on the board's serial terminal. Restore the main firmware
before launching NodeLink:

```powershell
cd C:\git_projects\lumaseq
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

## Board Monitor checks

Software checks cover the shared C/Python wire vector, signed units, validity
bits, rejected packets, sequence rollover/reset, optional discovery, per-board
isolation, initial read/notify delivery, stale and missing readings, reconnect,
bounded history, hidden timers, both themes, and the real Qt worker bridge.

The read-only hardware check requires updated firmware and one exact address:

    uv run pytest tests/hardware/test_board_monitor_live.py -s --run-hardware --device YOUR_BOARD_ADDRESS

It waits for three real samples with valid temperature, VDD, and board-received
RSSI, checks advancing device timestamps/sequences, and closes its connection.
It does not change LED playback. Like other hardware tests, it is skipped in
ordinary software runs unless explicitly enabled.

## AI Lab checks

Install the ai extra to run the NumPy/Keras checks:

    uv run --extra ai pytest tests

The base installation keeps its ordinary board features and GUI tests.
NumPy-dependent preparation checks and real TensorFlow subprocess checks skip
when their optional dependencies are absent. AI tests use fixture recordings;
they do not connect to physical hardware. Training/inference run in child
processes, including cancellation and reload checks.
