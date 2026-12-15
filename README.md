# NodeLink

NodeLink is a modular PySide6 workbench for connected microcontrollers.
LumaSeq is its first firmware profile. The application discovers BLE devices,
keeps each board in an independent session, and opens feature tabs for the
capabilities that board exposes.

## Current features

- A single main window with a persistent device sidebar.
- A global Settings page with saved Light/Dark appearance modes.
- Per-device Diagnostics with timestamped events, pause/clear, and CSV export.
- A sidebar pytest runner with unit, GUI, and opt-in hardware suites and CSV results.
- Scan nearby BLE devices into a searchable results dropdown.
- Connect, disconnect, and reconnect individual boards.
- Remember successfully connected boards across application restarts.
- Contextual feature tabs for the selected board, with independent per-board state.
- A second launch activates the existing NodeLink window.
- Automatically discovered feature tabs, firmware profiles, and transports.
- Live LumaSeq mode, running status, and interval from reads and notifications.
- Per-board pattern, speed, and Start/Stop controls.
- Four colored LED traces with scrolling history and LED indicators.
- Firmware-reported LED timing when available, with an estimated preview for older firmware.
- Compact controls and reported-state strip with a responsive timing display.
- Software tests with simulated boards and opt-in physical-board checks.

The LumaSeq tab controls Chase and Alternating pairs, Start/Stop, and ten step
intervals from 100 to 1000 ms. Smaller intervals are faster. Controls become
available after the connected board reports its initial state.
Dropdowns hold pending selections. Press **Start** to apply the selected pattern
and interval, then start or continue playback. The existing sequence keeps running
while you choose new settings. **Stop** stops playback without applying pending
selections. Start remains available during playback.
The state cards show actual board feedback. Pending selections survive notifications;
fields you have not edited continue following the board. Disconnecting discards
pending selections, and reconnecting loads the board's current state.

## Appearance and settings

Click **Settings** at the bottom of the left sidebar. Under **Appearance**, select
**Light** or **Dark**. The theme changes immediately and is restored the next time
NodeLink opens. This is an application preference, independent of the selected
board. Use **+ Connect a device** or select a sidebar device to leave Settings.
Connections, pending sequence choices, and each board's feature selection are
preserved while viewing Settings.

## Device diagnostics

Select a board, then open **Diagnostics**. Its event table records connection
changes, command requests, successful writes, reported state updates, and errors.
Times are shown in UTC. Command rows include the profile and packet bytes;
a successful write is separate from the state subsequently reported by firmware.

Each board keeps its own latest 1,000 events, including activity before opening
the tab. History remains available after disconnects and failed connections, and
continues across reconnects until NodeLink closes. Select an offline board in the
sidebar to inspect Diagnostics while offline.

**Pause view** freezes the displayed rows while recording continues. **Resume
view** shows the latest retained events. **Clear log** clears only this board,
including while paused. **Export CSV** saves a snapshot of the displayed rows,
with UTC timestamps, device IDs, event types, profiles, and details. Exporting
while paused saves the frozen view. Events arriving while the save dialog is
open are recorded but are not added to that export.

History is held in memory; export a session you want to keep before closing
NodeLink. Shared discovery failures remain on the connection page, since a
general scan error cannot be attributed to a specific board.

## Automated tests

Open **Automated tests** in the sidebar.
Choose **All**, **Unit**, **GUI**, or **Hardware** and click **Run suite**.
The page runs pytest directly and shows per-test results, failure details, and
live output. **Cancel** stops a run; **Export CSV** saves completed results.

Unit and GUI tests need no connected board or LED timing feedback. All skips
hardware tests unless explicitly included. Hardware tests require an exact
board address and disconnected NodeLink connections so the test process can
open its own Bluetooth connection. Export results you want to keep before
closing the app.

## AI Lab

AI Lab adds a CSCI 541-style autoencoder workflow for recorded board telemetry:
**Data -> Model -> Train -> Evaluate -> Live**. Record normal sessions, inspect
the Keras Sequential model, train with loss curves, evaluate held-out normal
data, save/load experiments, and compare actual/reconstructed live signals.
Model quality and false alarms are reported explicitly; scores are not fault
diagnoses or probabilities.

Install the optional AI dependencies with **uv sync --extra ai**, then launch
with **uv run --extra ai nodelink**. See [AI Lab](docs/ai-lab.md) and the companion
[course-style notebook](experiments/board_autoencoder.ipynb).

## Board Monitor

Connect updated firmware and select **Board monitor**. It displays a live
thermometer, supply-voltage dial, RSSI bars, and a 60-second graph for each.
Every reading is measured and sent by the device: chip temperature, MCU VDD
rather than USB voltage, and signal strength received by the board.

Unavailable sensors display --. Missing updates become visibly stale after
3.5 seconds; disconnect clears readings and history. The tab is discovered only
when firmware exposes the optional telemetry service, so older boards retain
their normal controls. See [the protocol and measurement details](docs/board-monitor-protocol.md).

## LED timing and legacy preview

New firmware exposes a separate, versioned LED timing characteristic. NodeLink
automatically selects **LED timing / board reports** when that channel is present.
Each report contains the LED mask, running status, sequence, and 64-bit board
uptime in ms. The timestamp follows successful GPIO writes; this is firmware
timing rather than electrical measurement at the pins.

The graph uses board timestamps, so delayed BLE delivery does not stretch edge
spacing. A separate viewport scrolls at a 60 FPS target between reports;
the latest report stays at its actual timestamp behind **NOW**. The viewport
never creates samples or extends measured levels into unreported time. Missing sequences leave a blank gap and marker; Diagnostics
records the gap and timing. A running stream without recent updates shows
**STALE** and unknown indicators. An advertised timing stream with no valid sample
shows **WAITING**. Invalid packets or a timing subscription failure are logged
without disabling controls.

Each board has independent timing history. Disconnect/reconnect clears its
waveform and starts a fresh comparison. History is bounded to eight seconds;
stopped time remains part of the board timeline. Only subscribed clients receive
timing notifications. Firmware drops oldest unsent reports if its bounded queue
fills. Sequence gaps mean missing accepted reports, not measured radio packet
loss. Board uptime and host receipt timestamps use different clocks and do not
directly measure one-way BLE latency.

### Older firmware

When the timing channel is absent, NodeLink retains its illustrative diagram
for LED0-LED3, labeled **Pattern preview**.
It follows the board's reported mode, interval, and running state. Pending
dropdown edits do not change the diagram. Chase shows sequential pulses;
Alternating pairs shows LED0/LED2 switching with LED1/LED3.
The display starts empty and records estimated transitions as time elapses.
New samples enter at the right-hand NOW edge and scroll left through a fixed
eight-second capture window. Changing mode or speed preserves the previous
history, which scrolls off naturally; older samples are never stretched or redrawn
using the new settings. Settings-change markers identify the transition.

Stop holds the captured history and turns the indicators off. Start resumes the
capture without erasing its history; stopped time is excluded from the held capture.
Only the visible running preview repaints; switching tabs does not reset its clock.

On this legacy path the preview is estimated from settings, so its phase can
differ from the physical LEDs. Its local phase resets when a reported
pattern/interval changes or playback starts. Disconnecting clears it.

## Run on Windows

```powershell
cd C:\git_projects\nodelink
uv sync
& ".\.venv\Scripts\python.exe" -m nodelink
```

After the initial sync, the Python command runs without activating an environment
or having uv on the current terminal's PATH.

Click **+ Connect a device**, then **Scan for devices**, select your board from the
dropdown, and click **Connect**. Its **Overview** and compatible feature tabs
appear across the top. Select a board in the sidebar list to switch devices.
The list scrolls when its contents exceed the available space. **Reconnect** and **Disconnect** act on the selected board.
**+ Connect a device** returns to discovery without disconnecting any boards.
Feature tabs stay with the selected board; discovery has no separate tab.

Successfully connected devices are remembered locally by transport/address.
Remembering a device does not pair it through Windows Bluetooth settings or
automatically connect it on startup. After restarting NodeLink, select a saved
board and click **Reconnect**; NodeLink resolves it through discovery if needed.
Physical button changes appear in the LumaSeq tab. Disconnecting or closing
NodeLink leaves the board's locally generated pattern running.

## Tests

Run the same suites from the command line:

```powershell
cd C:\git_projects\nodelink
uv run pytest tests
```

Run from the repository root. **uv run pytest tests** selects NodeLink's
project environment and dependencies automatically, without manual activation.
For plain **pytest tests**, first activate the environment in that terminal:

    .\.venv\Scripts\Activate.ps1
    pytest tests

A bare pytest command outside the active environment can select an unrelated
global Python installation and fail to import NodeLink or its dependencies.

Physical-board tests are skipped by default. They include a GUI control check
that changes settings, tests reconnect, and restores the original mode, speed,
and running setting. Leave the board buttons alone during the tests.
To select one board explicitly:

```powershell
cd C:\git_projects\nodelink
& ".\.venv\Scripts\python.exe" -m pytest -q -m hardware --run-hardware --device YOUR_BOARD_ADDRESS
```

See [Testing](docs/testing.md), [Architecture](docs/architecture.md), and
[the LumaSeq BLE contract](docs/lumaseq-protocol.md).

## Repositories

- **NodeLink:** desktop UI, transports, device profiles, and integration tests.
- **[LumaSeq](https://github.com/wags058/lumaseq):** firmware and Zephyr unit tests.

NodeLink has its own environment and lockfile. Its source has no runtime dependency
on the old `lumaseq/desktop` directory. That directory remains in the firmware
repository as an earlier working checkpoint.

## Multi-board support

Sessions and state are keyed by transport/device identifiers. Connecting, writing,
or disconnecting one board does not broadcast that operation to the others.
Two-board isolation is tested with simulated devices. The number of simultaneous
physical BLE links and scanning while connected depend on the computer's Bluetooth
adapter and operating system; more than one physical board has not yet been tested.

## Firmware updates

The **J-Link Firmware** sidebar tool programs the nRF54LM20B DK through
its debugger USB port. The board-specific **Firmware** tab installs selected signed
versions over encrypted Bluetooth, reconnects, checks application health, and
confirms the test image. See [firmware setup and updates](docs/firmware.md).

Both pages have a version dropdown populated by **Check for updates**, with signed
GitHub Release downloads from wags058/lumaseq. Select an earlier version for a
downgrade; the OTA action changes to **Downgrade firmware**. Logs and advanced J-Link options
are collapsed. Automated tests are available only from the sidebar.

## Morse code

Firmware 1.0.3 adds the optional **Morse code** feature. NodeLink sends text in
small chunks with board-reported buffer capacity; messages have no fixed length
limit. LED0 displays dashes and LED2 displays dots, with adjustable dot duration,
Send message, Stop, and board-reported progress. Starting Morse pauses the
sequencer; disconnecting or a sequencer control cancels it.

Update the board firmware and reconnect to discover the new tab. Older firmware
continues working with its existing tabs. See [Morse protocol and behavior](docs/morse-protocol.md).
