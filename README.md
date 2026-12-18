# NodeLink

[![Desktop checks](https://github.com/wags058/nodelink/actions/workflows/ci.yml/badge.svg)](https://github.com/wags058/nodelink/actions/workflows/ci.yml)

A Python/PySide6 desktop workbench for Bluetooth Low Energy devices. NodeLink
combines device control, live telemetry, diagnostics, automated verification,
and firmware updates in one window. Its companion firmware is
[LumaSeq](https://github.com/wags058/lumaseq), running on a Nordic nRF54LM20B DK.

This is a personal embedded-software portfolio project. Windows is the validated
desktop platform; hardware-free tests also exercise the protocol and UI layers.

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
| Morse receive | Capture a microphone tone, send envelopes to the board's neural decoder, and display returned text |
| Optional AI Lab | Record telemetry and train/evaluate a desktop autoencoder in an isolated worker process |

Feature tabs appear when a device exposes the corresponding services. Older
firmware keeps the controls it supports. A persistent sidebar and one main window
keep device selection separate from connection management.

## Quick start

Install Python 3.12 or newer and [uv](https://docs.astral.sh/uv/), then:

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

See [architecture and extension points](docs/architecture.md).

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

## Measurement and prototype limits

- Board monitor voltage is **MCU VDD**, not USB input voltage or charging power.
  Temperature is the chip's die temperature. RSSI is received signal strength,
  not a distance measurement.
- LED timestamps describe firmware GPIO completion, not simultaneous electrical
  measurements at the pins. Missing sequences are missing accepted reports,
  not a direct radio packet-loss measurement.
- Multiple-device isolation is software-tested; multiple physical boards have
  not yet been validated together.
- Neural Morse reception is experimental: A-Z and 0-9, a manually selected tone,
  and configured 7-15 WPM framing. Word spaces come from timing. It has bounded
  throughput and does not yet have a measured room-audio accuracy result.
  [Receiver details and benchmark limits](docs/morse-receive.md).

## Documentation

- [LumaSeq command and LED timing protocol](docs/lumaseq-protocol.md)
- [Board monitor wire format](docs/board-monitor-protocol.md)
- [Firmware setup, signatures, and updates](docs/firmware.md)
- [Morse playback](docs/morse-protocol.md) and [neural reception](docs/morse-receive.md)
- [Optional AI Lab](docs/ai-lab.md) and [example notebook](experiments/board_autoencoder.ipynb)

## Licensing

No project-wide open-source license is currently granted. Third-party notices
are retained with their corresponding material.
