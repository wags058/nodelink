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

## Global settings and appearance

The bottom sidebar Settings action opens ui/settings.py as a global page outside
the device feature tabs. MainWindow tracks connection, device, and settings views
explicitly. Background session events update board state without replacing an
open Settings page. Selecting a device restores its existing feature selection.

ui/preferences.py separates AppPreferences from DeviceStore. Appearance uses the
appearance/theme QSettings key; remembered devices retain their existing key.
The application loads the saved appearance before creating the window. Tests
inject temporary INI-backed preferences instead of writing user settings.
ui/theme.py defines the Light/Dark color tokens, palette roles, and shared styles.

Additional settings can be implemented as separate widgets added to
SettingsPage.sections, with persistence methods added to AppPreferences. They do
not require changes to transports or firmware profiles.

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
Its FeatureContext identifies exactly one board. Control panels use
`context.send_command(profile_id, payload)`; there is no implicit broadcast.

The LumaSeq feature delegates its controls to features/_lumaseq_controls.py.
Protocol encoders validate and create command packets. Dropdown changes edit local
pending values and send nothing. Start snapshots the selected mode and interval,
then sends an ordered group: mode, interval, running=true. A per-session asyncio
lock prevents other writes to that board from interleaving the group; other boards
remain independent. A failed write aborts the remaining commands. This is an
ordered sequence of GATT writes, not an atomic firmware transaction.
Stop sends only running=false and does not apply pending values.
Controls require command capability and an initial state snapshot.

Pending fields survive unrelated/intermediate notifications. Unedited fields follow
board updates. Once the submitted settings are reported as running, controls resume
following board state while preserving any newer edits. Disconnecting clears drafts.
Reported cards change only on board feedback. A write response confirms command
validation/queueing; it does not itself confirm that the settings were applied.

The timing display is isolated in features/_lumaseq_waveform.py, with a pure
clock/pattern model in features/_lumaseq_preview_model.py. It consumes only
reported state through the feature panel; no control signals feed the preview.
A monotonic clock drives phase independently of repaint frequency. The model
records estimated LED-mask transitions in a bounded deque, plus settings-change
markers. Its capture time is independent of the current pattern's phase. New
mode/interval reports reanchor phase without discarding the old trace.
The renderer draws only elapsed segments in a fixed eight-second window ending
at NOW, so no future waveform is pre-populated and old samples are never rescaled.
Trimming retains a predecessor for the level at the left edge. Long gaps rebuild
only the retained window, with at most 512 transitions and 32 markers.

The 33 ms repaint timer runs only while the widget is visible and playback is
running. Hiding stops repainting without stopping its clock. Stop holds capture
time and turns indicators off; Start continues the same capture with a new local
phase. Disconnect clears history and timing.

The preview is explicitly labeled as derived timing. It does not claim alignment
with hardware LED phase; that requires an extension to firmware timing telemetry.
No additional BLE traffic or plotting dependency is introduced.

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
