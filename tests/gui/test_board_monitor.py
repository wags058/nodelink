import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus, TransportDefinition
from nodelink.protocols.board_monitor import MONITOR_UUID, BoardSample
from nodelink.ui.controller import AppController
from nodelink.ui.theme import apply_theme
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait
from tests.monitor_fakes import MonitorTransport

pytestmark = pytest.mark.gui


def connect(window, controller, device, monitor=True):
    capabilities = {"lumaseq.state", "lumaseq.commands"}
    if monitor:
        capabilities.add("board.monitor")
    controller.session_changed.emit(
        SessionInfo(
            device,
            SessionStatus.CONNECTED,
            frozenset(capabilities),
            ("lumaseq",),
        )
    )
    return window.workspaces[device.id].panels.get("board_monitor")


def show_monitor(window, device):
    window.select_device(device.id)
    index = next(i for i in range(window.tabs.count()) if window.tabs.tabData(i) == "board_monitor")
    window.tabs.setCurrentIndex(index)


def test_telemetry_is_reported_per_board_and_absent_on_legacy_firmware(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    a, b = FakeTransport().devices
    try:
        panel = connect(window, controller, a)
        assert connect(window, controller, b, False) is None
        show_monitor(window, a)
        assert panel.temperature.value_label.text() == "--"
        controller.state_changed.emit(a.id, "board.monitor", BoardSample(26.5, 1.801, -67, 1, 1000))
        assert panel.temperature.value_label.text() == "79.70 °F"
        assert panel.voltage.value_label.text() == "1.801 V"
        assert panel.rssi.value_label.text() == "-67 dBm"
        assert panel.temperature.gauge.live
        assert len(panel.temperature.chart.points) == 1
        assert panel.temperature.chart.points[-1][1] == pytest.approx(79.7)
        assert panel.temperature.gauge.value == pytest.approx(79.7)
        assert "Min 79.70" in panel.temperature.statistics.text()
        assert "Max 79.70" in panel.temperature.statistics.text()
        controller.state_changed.emit(b.id, "board.monitor", BoardSample(50, 3.3, -90, 2, 2000))
        assert panel.temperature.value_label.text() == "79.70 °F"
        assert controller.calls == []
    finally:
        window.close()
        qapp.processEvents()


def test_missing_stale_disconnect_and_reconnect_never_claim_live_values(qapp, monkeypatch):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    a = FakeTransport().devices[0]
    now = [10.0]
    monkeypatch.setattr("nodelink.features.board_monitor.time.monotonic", lambda: now[0])
    try:
        panel = connect(window, controller, a)
        show_monitor(window, a)
        controller.state_changed.emit(a.id, "board.monitor", BoardSample(None, 1.8, None, 1, 1000))
        assert panel.temperature.value_label.text() == "--"
        assert panel.temperature.state_label.text() == "Unavailable"
        assert panel.voltage.gauge.live
        now[0] = 14.0
        panel.refresh()
        assert "Stale" in panel.status.text()
        assert not panel.voltage.gauge.live
        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        assert panel.latest is None
        assert panel.voltage.value_label.text() == "--"
        assert not panel.voltage.chart.points
        reopened = connect(window, controller, a)
        assert reopened.latest is None
        assert reopened.voltage.value_label.text() == "--"
    finally:
        window.close()
        qapp.processEvents()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_monitor_renders_at_minimum_size_and_history_is_bounded(qapp, theme):
    old = qapp.property("nodelinkTheme") or "light"
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    a = FakeTransport().devices[0]
    try:
        panel = connect(window, controller, a)
        show_monitor(window, a)
        for seq in range(240):
            panel.on_state("board.monitor", BoardSample(25 + seq / 100, 1.8, -70, seq, seq * 1000))
        assert len(panel.temperature.chart.points) <= 61
        assert panel.timer.isActive()
        apply_theme(qapp, theme)
        window.resize(860, 560)
        qapp.processEvents()
        assert not panel.grab().isNull()
        window.show_settings()
        assert not panel.timer.isActive()
    finally:
        window.close()
        qapp.processEvents()
        apply_theme(qapp, old)


def test_real_worker_stream_initial_read_errors_and_reconnect(qapp):
    transport = MonitorTransport()
    _, profiles, features = load_extensions()
    controller = AppController([TransportDefinition("fake", lambda: transport)], profiles)
    window = MainWindow(controller, features)
    window.show()
    try:
        controller.scan()
        qt_wait(lambda: window.connections.device_combo.count() == 2)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                "fake:a" in window.workspaces
                and window.workspaces["fake:a"].panels["board_monitor"].latest is not None
            )
        )
        panel = window.workspaces["fake:a"].panels["board_monitor"]
        connection = transport.connections["fake:a"]
        connection.emit_monitor(sequence=2, uptime=2000, temp=2850, mv=1798, rssi=-80)
        qt_wait(lambda: panel.temperature.value_label.text() == "83.30 °F")
        connection.emit_monitor(sequence=1, uptime=1000, temp=1000)
        qapp.processEvents()
        assert panel.temperature.value_label.text() == "83.30 °F"
        connection.notifications[MONITOR_UUID](b"bad")
        qt_wait(
            lambda: any(
                e.kind == "Error" and e.profile_id == "board.monitor"
                for e in controller.diagnostics.snapshot("fake:a")
            )
        )
        assert window.sessions["fake:a"].status == SessionStatus.CONNECTED
        assert not connection.writes
        controller.disconnect_device("fake:a")
        qt_wait(lambda: panel.latest is None)
        controller.connect_device("fake:a")
        qt_wait(
            lambda: (
                window.workspaces["fake:a"].panels["board_monitor"] is not panel
                and window.workspaces["fake:a"].panels["board_monitor"].latest is not None
            )
        )
        assert window.workspaces["fake:a"].panels["board_monitor"].latest.sequence == 1
    finally:
        window.close()
        qt_wait(lambda: controller.is_stopped)
        qapp.processEvents()
