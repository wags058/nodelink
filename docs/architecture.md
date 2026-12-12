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

The sidebar keeps connected, connecting, and remembered offline boards in one
list. Its vertical scrollbar appears only when needed, and background status
updates preserve the scroll position. DeviceStore persists successful
device identities using QSettings; it stores no active connection state.
Saved devices start offline. Reconnecting resolves a saved identity through the
transport's discovery path when the worker has no native discovery object.
Disconnecting hides live feature tabs. FeatureDefinition.available_offline keeps
Diagnostics, AI Lab, and Firmware available for compatible boards; project test
results remain on the independent sidebar page.

ui/theme.py owns the palette and styling. ui/single_instance.py uses a per-user
process lock and local activation channel before starting the connection worker,
so a second launch raises the existing window rather than creating another client.

## Shared UI support

ui/widgets.py builds wrapped labels, button rows, read-only tables, and frameless
scroll containers. ui/firmware_widgets.py adds the shared firmware card and log.
RefreshingFeaturePanel in ui/feature.py owns the visible-only 500 ms refresh timer
used by Board Monitor and AI Lab. The waveform keeps its separate 60 FPS scheduler.

ui/processes.py configures Python worker environments and reads JSON event lines.
Each process has its own byte buffer, preserving UTF-8 split across stdout chunks.
Feature stores retain their own completion, error, cancellation, and shutdown rules.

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

## Per-device diagnostics

core/diagnostics.py defines immutable UTC-timestamped DiagnosticEvent records,
a bounded DiagnosticHistory, and CSV snapshot export. DeviceHub emits diagnostic
events where session changes, accepted state snapshots, and GATT writes actually
occur. It records requests before attempting writes, and successful acknowledgments
after writes return. Command validation/write failures remain exceptions and are
also recorded against the originating device. Stale/duplicate state snapshots do
not create diagnostic state events. Acknowledgments do not imply applied settings.

AppController routes worker events through a Qt signal to the decorated record
slot in ui/diagnostics.py. That GUI-owned DiagnosticsStore holds the latest 1,000
events per device independently of workspace lifetime. Messages are capped at
4,096 characters and command hex previews at 128 bytes. Global discovery failures
continue through the existing operation_failed path rather than being assigned to
an arbitrary board.

features/diagnostics.py is an automatically discovered generic feature. Its
read-only table refreshes at most every 100 ms while visible; hidden views do not
repaint. Pausing holds an immutable view snapshot while the store continues to
record and evict old events. Clear affects only the selected device. CSV export
captures the displayed snapshot before opening the save dialog and reports file
errors within the panel without clearing history.

Diagnostics remains available offline, including for a failed first connection. Rebuilding a workspace after reconnect uses the shared store so the
earlier connection history remains inspectable. Logs are not saved automatically
or restored across application restarts.

## Automated verification

verification/results.py defines immutable options, check results, progress snapshots,
and CSV reports. verification/evaluate.py checks board sequences and each adjacent
source-timestamp interval. Missing sequences are never interpolated into a timing
measurement. The stopped anchor excludes command latency from the first LED step,
but verifies the initial mask when its report is present.

verification/session.py observes exactly one connection via generic DeviceHub
listeners and bounded capture storage. Hub command ownership blocks manual writes
to the claimed board, including writes queued before the claim. An already executing
batch finishes before original settings are read. Other devices retain independent
locks and sessions. Fresh profile reads pass through the normal revision filtering
and state routing.

verification/runner.py owns suite tasks on the pytest hardware test's asyncio loop. It saves
original settings before mutation, checks Stop and six mode/speed combinations, and
attempts confirmed restoration in its cleanup path. Cancellation wakes capture waits;
reads/writes and feedback waits are bounded. Cleanup stays bound to the original
connection object, so reconnect cannot receive a stale restoration.

The verification engine is used by opt-in pytest hardware tests, outside the
application's BLE worker. NodeLink has no separate board-timing test UI, GUI
verification store, or controller suite manager.

ui/project_test_runner.py owns one QProcess per MainWindow for the sidebar
Automated tests page. Results survive workspace recreation and remain available
until the app closes or another run begins. The child uses the app's Python environment
and repository root, runs pytest offscreen, streams output, and returns a JUnit
report for the results table and CSV export. Software tests require no board.
Hardware arguments are only added for an explicit opt-in with a board address;
existing NodeLink connections must be disconnected first. pytest_worker.py
watches for a cancellation request and interrupts pytest so normal finally
cleanup can run. A timeout kills a child that cannot finish cancellation.
Closing the window cancels a project run before allowing the window to close.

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
to restrict it to compatible firmware. Set available_offline=True when retained
results or tools should stay accessible after disconnect.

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

A precise, fractionally paced timer targets 60 FPS while the widget is visible
and playback is running. Late frames are skipped instead of queued. Hiding stops repainting without stopping its clock. Stop holds capture
time and turns indicators off; Start continues the same capture with a new local
phase. Disconnect clears history and timing.

The legacy preview is labeled as derived timing and uses no additional BLE
traffic. If the optional lumaseq.timing profile matches, the renderer instead uses
features/_lumaseq_reported_model.py. Its bounded model positions source uptime
differences, generates no inferred edges, and marks missing intervals as unknown.
The renderer starts a separate path after gaps and ends the measured trace at
the latest sample. A separate monotonic viewport clock scrolls between reports;
it never creates source samples or extends a measured level into unreported
time. The latest-report indicator follows its real timestamp behind NOW.
Viewport time remains continuous under arrival jitter and freezes when stopped
or stale. Incoming packets do not reset the repaint schedule.

profiles/lumaseq_timing.py is a separate read/notify profile; the existing control
profile is unchanged. DeviceProfile.fatal_state_errors defaults to true; this
optional stream sets it false to preserve controls after malformed data or a
subscription failure. Its diagnose_update callback emits per-device gap warnings.
State diagnostics include board uptime, mask, and sequence alongside host receipt
timestamps. Unknown versions are rejected instead of interpreted as v1 layouts.
No new plotting dependency is introduced.

## Add different firmware

Add a pure protocol decoder under `protocols/`, then a file under `profiles/`
exporting a `PROFILE = DeviceProfile(...)`. Declare the service, channels,
capabilities, decoder, and snapshot-ordering rule. Add feature tabs that require
those capabilities and tests for valid/invalid packets.

Different MCU hardware can use an existing profile if it implements the same
protocol. Breaking protocol changes need a distinct version/identifier and decoder;
LumaSeq timing packets carry a version byte; there is no general firmware-version characteristic.

## Add another transport later

A transport file exports `TRANSPORT = TransportDefinition(id, factory)`.
Implement discovery and the Connection interface in `core/contracts.py`.
Device IDs must include a transport namespace, such as `ble:ADDRESS`.
BLE uses UUIDs as service/channel identifiers; a future adapter can expose its own
logical identifiers without putting transport-specific code in feature widgets.

Extension files are trusted application source, not downloaded third-party code.
Helper modules inside an extension package should start with an underscore so
discovery does not expect a FEATURE, PROFILE, or TRANSPORT export.

## Board Monitor

protocols/board_monitor.py validates a versioned 20-byte packet with independent
validity bits and rollover-aware sequence ordering. profiles/board_monitor.py
matches its separate BLE service and marks stream errors nonfatal.
features/board_monitor.py owns per-board readings and bounded source-time history;
_monitor_visuals.py paints theme-aware gauges and graphs without another plotting
dependency. Values are never sourced from commands, PC advertisement RSSI, or
simulated data in production. A visible-panel timer only tracks staleness;
received samples drive the visuals. See [the contract](board-monitor-protocol.md).

## AI experiment ownership

ui/ai.py holds per-device recordings, experiment state, live windows, and scores
independently of feature-widget lifetime. MainWindow routes sessions and samples
to it once; panels observe its changed signal. Disconnect finalizes recording
and clears live source windows without discarding saved experiment results.
The AI Lab tab remains accessible offline after a first compatible connection.

ai/data.py validates CSV and prepares a chronological split before windowing.
ai/model.py defines the class-style Keras pipeline and saved experiment format.
ai/worker.py runs TensorFlow in isolated training and persistent inference
processes, using JSON messages. Qt never imports the neural-network backend.
Only one training job and one live inference process are active at a time.
Inference has one in-flight request, rejects obsolete responses, and pauses
when fresh contiguous telemetry is unavailable. Application shutdown finalizes
recordings and terminates child processes.

features/ai_lab.py implements five workflow pages; _ai_charts.py draws the plots
with Qt. Models remain PC-side. See [AI Lab](ai-lab.md) for the data contract,
threshold calibration, evaluation limits, and notebook workflow.

## Firmware operations

FirmwareManager runs on the existing connection worker and claims the selected
board command channel. Its GUI-thread FirmwareStore retains progress and logs
across reboot-driven workspace recreation. SmpClient frames CBOR requests over
that connection, follows reported upload offsets, and uses image hashes for
post-boot confirmation. Host package digests are integrity checks; MCUboot
verifies ECDSA signatures before boot. DeviceProfile.notify allows read-only
firmware identity without a notification subscription.

WiredFlasher runs Nordic tooling in a separate process. It validates package
and chip identity, uses an explicitly selected probe, and verifies programming.
Firmware operations coordinate disconnect, application close, and hardware
tests. BLE backend cleanup is unconditional after remote disconnect, because
WinRT service handles require explicit disposal even when no link remains.

ReleaseDownloads performs GitHub metadata checks and package downloads in child
processes. Authentication reuses existing GitHub credentials without prompting
or persisting tokens. Firmware panels remain responsive and trigger the existing
FirmwareManager only after package integrity/version checks complete. Update
state is device-scoped; J-Link uses its own download state. Global pytest
navigation has a single sidebar page and no per-board feature plugin.
