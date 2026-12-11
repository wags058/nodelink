# Architecture and extension points

## Responsibilities

| Location | Responsibility |
| --- | --- |
| `core/contracts.py` | Device, session, transport, and firmware-profile interfaces |
| `core/hub.py` | Independent connection tasks and per-device state routing |
| `core/registry.py` | Discover extension files and reject duplicate identifiers |
| `transports/` | Communication adapters; BLE is implemented first |
| `profiles/` | Match firmware services/channels and decode their state |
| `protocols/` | Pure packet parsing, identifiers, and revision rules |
| `features/` | Individual feature-tab widgets |
| `ui/` | Shared window, board workspaces, and the Qt/asyncio bridge |

MCU models are not hardcoded into the window. Profiles match exposed firmware
services/channels, and feature tabs declare required capabilities. Multiple
profiles can match the same board. Unrecognized firmware still gets an Overview
workspace instead of being treated as LumaSeq.

## Thread and session ownership

Qt widgets live on the GUI thread. A single persistent asyncio loop lives on a
background thread and owns all BLE clients, scans, reads, subscriptions, and writes.
Qt signals deliver events back to decorated GUI slots.

Every event includes a device ID. Each session owns its own connection and latest
state for each matched profile. Revision filtering resets for a new session so a
board reset does not leave a reconnect permanently rejecting lower revisions.
Closing the window cancels connection tasks and awaits disconnect cleanup.

Notifications are subscribed before the initial state read. Profiles decide whether
a snapshot is newer, preventing an older read/notification from replacing newer state.

## Window and navigation

One MainWindow owns a persistent DeviceSidebar, a single contextual QTabBar, and
a QStackedWidget. The sidebar's + Connect a device button opens discovery as a
page rather than a tab, temporarily hiding the device's feature tabs. Selecting
a device in the sidebar restores its feature tabs, including when that device
is already selected. Each DeviceWorkspace owns
a stack of feature panels; selecting a sidebar device rebuilds the top tabs from
that board's capabilities and restores its last feature selection.
All workspaces and panels are explicitly parented inside the main window.

The sidebar keeps connected, connecting, and remembered offline boards. Its
device dropdown and list share one selection. DeviceStore persists successful
device identities using QSettings; it stores no active connection state.
Saved devices start offline. Reconnecting resolves a saved identity through the
transport's discovery path when the worker has no native discovery object.
Disconnecting removes feature tabs for that board but keeps it available to reconnect.

ui/theme.py owns the palette and styling. ui/single_instance.py uses a per-user
process lock and local activation channel before starting the connection worker,
so a second launch raises the existing window rather than creating another client.

## Add a feature tab

Add a file such as `src/nodelink/features/notes.py` and restart NodeLink:

```python
from PySide6.QtWidgets import QLabel, QVBoxLayout
from nodelink.ui.feature import FeatureDefinition, FeaturePanel

class NotesPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        QVBoxLayout(self).addWidget(QLabel("A new board tool"))

FEATURE = FeatureDefinition(
    id="notes",
    title="Notes",
    factory=NotesPanel,
)
```

No central import list or window change is required. Empty required capabilities
make this tab available on every connected board. Set `required_capabilities`
to restrict it to compatible firmware.

A panel receives `on_session(info)` and `on_state(profile_id, state)`.
Its FeatureContext identifies exactly one board. Future control panels can use
`context.send_command(profile_id, payload)`; there is no implicit broadcast.

## Add different firmware

Add a pure protocol decoder under `protocols/`, then a file under `profiles/`
exporting a `PROFILE = DeviceProfile(...)`. Declare the service, channels,
capabilities, decoder, and snapshot-ordering rule. Add feature tabs that require
those capabilities and tests for valid/invalid packets.

Different MCU hardware can use an existing profile if it implements the same
protocol. Breaking protocol changes need a distinct version/identifier and decoder;
the current LumaSeq firmware does not advertise a firmware-version characteristic.

## Add another transport later

A transport file exports `TRANSPORT = TransportDefinition(id, factory)`.
Implement discovery and the Connection interface in `core/contracts.py`.
Device IDs must include a transport namespace, such as `ble:ADDRESS`.
BLE uses UUIDs as service/channel identifiers; a future adapter can expose its own
logical identifiers without putting transport-specific code in feature widgets.

Extension files are trusted application source, not downloaded third-party code.
Helper modules inside an extension package should start with an underscore so
discovery does not expect a FEATURE, PROFILE, or TRANSPORT export.