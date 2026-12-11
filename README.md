# NodeLink

NodeLink is a modular PySide6 workbench for connected microcontrollers.
LumaSeq is its first firmware profile. The application discovers BLE devices,
keeps each board in an independent session, and opens feature tabs for the
capabilities that board exposes.

## Current features

- A single main window with a persistent device sidebar.
- Scan nearby BLE devices into a searchable results dropdown.
- Connect, disconnect, and reconnect individual boards.
- Remember successfully connected boards across application restarts.
- Contextual feature tabs for the selected board, with independent per-board state.
- A second launch activates the existing NodeLink window.
- Automatically discovered feature tabs, firmware profiles, and transports.
- Live LumaSeq mode, running status, and interval from reads and notifications.
- Software tests with simulated boards and opt-in physical-board checks.

The first LumaSeq tab displays state. Pattern controls are the next GUI increment.
The backend already routes commands to one explicit device/profile pair.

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
appear across the top. Use the sidebar list or its device selector to switch
boards. **Reconnect** and **Disconnect** act on the selected board.
**+ Connect a device** returns to discovery without disconnecting any boards.
Feature tabs stay with the selected board; discovery has no separate tab.

Successfully connected devices are remembered locally by transport/address.
Remembering a device does not pair it through Windows Bluetooth settings or
automatically connect it on startup. After restarting NodeLink, select a saved
board and click **Reconnect**; NodeLink resolves it through discovery if needed.
Physical button changes appear in the LumaSeq tab. Disconnecting or closing
NodeLink leaves the board's locally generated pattern running.

## Tests

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q
```

Physical-board tests are skipped by default. To select one board explicitly:

```powershell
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