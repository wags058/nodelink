# NodeLink

[![Desktop checks](https://github.com/wags058/nodelink/actions/workflows/ci.yml/badge.svg)](https://github.com/wags058/nodelink/actions/workflows/ci.yml)

A Python/PySide6 desktop workbench for Bluetooth Low Energy devices. NodeLink
combines device control, live telemetry, diagnostics, automated verification,
and firmware updates in one window. Its companion firmware is
[LumaSeq](https://github.com/wags058/lumaseq), running on a Nordic nRF54LM20B DK.

I built NodeLink alongside LumaSeq to bring board controls, telemetry, and testing
into one desktop application. It is a personal portfolio project and remains
under development. Windows is the validated desktop platform; hardware-free
tests also exercise the protocol and UI layers.

## Project status

The LED controls, telemetry, diagnostics, Morse playback, firmware tools, and
automated tests are implemented. They provide a working demonstration of the
desktop application and its firmware integration.

**The neural Morse decoder is unfinished.** The microphone-to-board-to-text path
is implemented, but reliable real-world decoding has not been established.
Accuracy, character framing, and sustained throughput still need work. Treat
Morse receive as an experiment, rather than a completed feature.

| Area | Current status |
| --- | --- |
| Desktop controls and telemetry | Implemented, with software tests and selected board checks |
| Morse transmission | Implemented, with playback timing controlled by the board |
| Neural Morse reception | Experimental and unfinished; real microphone accuracy is unmeasured |
| Desktop AI Lab | Optional telemetry experiment; requires additional Python packages |
| Other operating systems and multiple physical boards | Not yet validated |

An unfinished decoder does not prevent using the rest of the application.

## Features

| Area | What it does |
| --- | --- |
| Device sessions | Discover, connect, reconnect, and remember devices independently |
| LumaSeq controls | Select LED patterns, start/stop playback, and adjust timing |
| Reported LED timing | Plot timestamped transitions from firmware; mark missing or stale reports |
| Board monitor | Display device-reported chip temperature, MCU supply voltage, and received BLE RSSI |
| Diagnostics | Keep bounded per-device event history and export CSV |
| Verification | Run software suites and explicitly selected physical-board checks |
| Firmware updates | Validate packages, program through J-Link, and install signed updates over encrypted BLE |
| Morse playback | Stream text to the board with synchronized LED progress and optional desktop sound |
| Morse receive (unfinished) | Capture a microphone tone, send envelopes to the board's neural decoder, and display returned text |
| Optional AI Lab | Record telemetry and train/evaluate a desktop autoencoder in an isolated worker process |

Feature tabs appear when a device exposes the corresponding services. Older
firmware keeps the controls it supports. A persistent sidebar and one main window
keep device selection separate from connection management.

## Requirements

- Windows with Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).
- A working Bluetooth LE adapter and a board running compatible firmware.
  LumaSeq is the currently validated companion.
- For wired programming, the DK's USB debug connection and Nordic/J-Link tooling.
  See [firmware setup](docs/firmware.md) for the required tools.
- For the experimental receiver, a computer microphone, desktop microphone
  permission, and firmware that includes the receive service.

No additional wiring is needed to try LumaSeq's LED controls and board telemetry.
The computer and development board are enough.

## Quick start

From a terminal:

```powershell
git clone https://github.com/wags058/nodelink.git
cd nodelink
uv sync --locked
uv run nodelink
```

Use **+ Connect a device**, scan, select the intended board, and connect.
Select a remembered board to reconnect later. Closing NodeLink leaves ordinary
LED sequencing running on the board; streamed Morse playback is cancelled on
disconnect.

After the initial sync, Windows can also launch the application directly:

```powershell
.\.venv\Scripts\python.exe -m nodelink
```

For the optional desktop AI Lab:

```powershell
uv sync --locked --extra ai
uv run --extra ai nodelink
```

TensorFlow is optional. It is not required for device controls, telemetry,
firmware updates, Morse playback, or receiving characters from the board.

## Try the working features

1. Program the board with [LumaSeq](https://github.com/wags058/lumaseq), launch
   NodeLink, and connect to the intended device.
2. Open the LumaSeq controls. Select a pattern and interval, then start playback.
   Compare the LEDs on the board with the reported state and timing display.
3. Open Board Monitor to see die temperature, MCU supply voltage, and received
   BLE RSSI. These are board measurements, not charging-power measurements.
4. Use Diagnostics to inspect connection events and command activity. Export a
   CSV if you want to keep a snapshot.
5. Try a short message in Morse playback. The board controls LED timing; the
   desktop follows its progress and can provide sound.

The **Automated tests** sidebar page runs the project's software tests. Physical
board tests require a separate, explicit selection and an available board.

## Architecture

- **Qt GUI thread:** windows, feature panels, and displayed state.
- **Persistent asyncio worker:** owns BLE discovery, clients, reads, subscriptions,
  and ordered device-scoped command batches.
- **Profiles:** match services and decode versioned packets.
- **Feature panels:** declare capabilities and are discovered automatically.
- **Separate processes:** isolate training, test runs, downloads, and wired flashing
  from the GUI's event loop.

Sessions, state, command ownership, and diagnostics are scoped to each device.
Telemetry histories and upload queues are bounded. Software tests cover session
isolation, reconnects, malformed packets, cancellation, and worker cleanup.

The separation lets a feature panel change without taking over the BLE client's
event loop. A command targets one device; its write response and the board's
reported state remain separate events.

| Source | Responsibility |
| --- | --- |
| `src/nodelink/core/` | Session ownership, state routing, diagnostics, and shared contracts |
| `src/nodelink/transports/` | BLE discovery and communication |
| `src/nodelink/profiles/` | Recognize firmware services and expose capabilities |
| `src/nodelink/protocols/` | Packet encoding, decoding, and revision handling |
| `src/nodelink/features/` | Device feature tabs |
| `src/nodelink/ui/` | Main window, shared widgets, and worker coordination |
| `tests/` | Protocol, session, GUI, and opt-in hardware checks |

See [architecture and extension points](docs/architecture.md) for the ownership
rules and a small example of adding a tab.

## Checks and tests

```powershell
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest -q
```

Software tests use simulated devices and offscreen Qt. Physical-board tests are
skipped unless explicitly requested. Disconnect the board in NodeLink before
running a hardware suite:

```powershell
uv run pytest -q -m hardware --run-hardware --device YOUR_BOARD_ADDRESS
```

Some hardware tests change settings and restore them afterward. More detail is
available in [testing](docs/testing.md). GitHub Actions runs source checks and
hardware-free tests on Windows.

## Unfinished Morse receiver

The receive experiment splits the work between the computer and the board:

| Location | Work performed |
| --- | --- |
| Computer | Capture microphone audio, extract the selected tone's amplitude envelope, frame characters, and infer word spaces from timing |
| nRF54LM20B | Run the selected neural character classifier on each uploaded 64-sample envelope |
| NodeLink receive tab | Match returned results to pending input and append the decoded characters |

TensorFlow is not used in the desktop receive path. The model is exported to C
for the board; its training and export tools live in LumaSeq.

Current support is limited to A-Z and 0-9, a manually selected tone, and configured
7-15 WPM framing. It does not handle punctuation, automatic speed detection, or
overlapping stations. The 1.0.4 hardware baseline took about 1.27 seconds per
character before BLE overhead. That limits sustained input even when the
framing control accepts a faster speed.

Saved synthetic inputs check the implementation, and a synthetic SOS test
exercised the audio front end and board together. Neither establishes reliable
decoding from a microphone in a room. A representative real-audio evaluation,
better framing, and throughput improvements remain future work.

If you try it, begin with a short message at 600 Hz and 8 WPM in a quiet room.
Expect mistakes and leave pauses. See [receiver setup and benchmark limits](docs/morse-receive.md)
for the protocol, measured checks, and current restrictions.

## Measurement and prototype limits

- Board monitor voltage is **MCU VDD**, not USB input voltage or charging power.
  Temperature is the chip's die temperature. RSSI is received signal strength,
  not a distance measurement.
- LED timestamps describe firmware GPIO completion, not simultaneous electrical
  measurements at the pins. Missing sequences are missing accepted reports,
  not a direct radio packet-loss measurement.
- Multiple-device isolation is software-tested; multiple physical boards have
  not yet been validated together.
- Software tests and a successful firmware build do not replace physical-board
  or audio validation. Hardware checks are selected explicitly, and the decoder's
  synthetic benchmarks are reported separately from real-world performance.

## Documentation

- [LumaSeq command and LED timing protocol](docs/lumaseq-protocol.md)
- [Board monitor wire format](docs/board-monitor-protocol.md)
- [Firmware setup, signatures, and updates](docs/firmware.md)
- [Morse playback](docs/morse-protocol.md) and [neural reception](docs/morse-receive.md)
- [Optional AI Lab](docs/ai-lab.md) and [example notebook](experiments/board_autoencoder.ipynb)

## Licensing

No project-wide open-source license is currently granted. Third-party notices
are retained with their corresponding material.
