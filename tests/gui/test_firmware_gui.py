import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.firmware.package import SMP_SERVICE, TARGET
from nodelink.profiles.firmware import FirmwareInfo
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController
from tests.unit.test_firmware import package_file

pytestmark = pytest.mark.gui


def test_initial_flash_is_reachable_without_ble_or_confirmation_checkbox(
    qapp, tmp_path, monkeypatch
):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        window.show()
        QTest.mouseClick(window.sidebar.firmware_button, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.firmware_tools
        page = window.firmware_tools
        assert not page.program.isEnabled()
        window.wired.package = str(package_file(tmp_path))
        page.local_version = "1.0.1+0"
        window.wired.probes = [{"serial": "123", "board": "PCA10184"}]
        page.refresh()
        assert not hasattr(page, "ack")
        assert page.program.isEnabled()
        flashed = []
        monkeypatch.setattr(window.wired, "flash", lambda serial: flashed.append(serial))
        QTest.mouseClick(page.program, Qt.MouseButton.LeftButton)
        assert flashed == ["123"]
        assert controller.calls == []
        window.wired.active = True
        page.refresh()
        assert not page.program.isEnabled()
        window.close()
        assert window.isVisible()
    finally:
        window.wired.active = False
        window.close()
        qapp.processEvents()


def test_firmware_page_retains_results_across_reboot(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    device = FakeTransport().devices[0]
    info = SessionInfo(
        device,
        SessionStatus.CONNECTED,
        frozenset({"firmware.info"}),
        ("firmware.info",),
        (SMP_SERVICE,),
    )
    try:
        controller.session_changed.emit(info)
        controller.state_changed.emit(
            device.id, "firmware.info", FirmwareInfo("lumaseq", TARGET, "1.0.0+0")
        )
        panel = window.workspaces[device.id].panels["firmware"]
        assert panel.check.isEnabled()
        assert "1.0.0" in panel.identity.text()
        controller.firmware.record(
            {
                "device_id": device.id,
                "phase": "reconnect",
                "message": "Reconnecting...",
                "active": True,
                "cancellable": False,
                "progress": 100,
            }
        )
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert any(window.tabs.tabData(i) == "firmware" for i in range(window.tabs.count()))
        assert not panel.cancel.isEnabled()
        controller.session_changed.emit(info)
        recreated = window.workspaces[device.id].panels["firmware"]
        assert recreated is not panel
        assert recreated.status.text() == "Reconnecting..."
        assert recreated.progress.value() == 100
        assert not recreated.update.isEnabled()
    finally:
        controller.firmware.state(device.id).active = False
        window.close()
        qapp.processEvents()


def test_jlink_readiness_tracks_ble_and_project_test_activity(qapp, tmp_path):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    device = FakeTransport().devices[0]
    try:
        window.show()
        window.show_firmware_tools()
        page = window.firmware_tools
        window.wired.package = str(package_file(tmp_path))
        page.local_version = "1.0.1+0"
        window.wired.probes = [{"serial": "123", "board": "PCA10184"}]
        page.refresh()
        assert page.program.isEnabled()

        controller.session_changed.emit(SessionInfo(device, SessionStatus.CONNECTED))
        assert not page.program.isEnabled()
        assert "Disconnect" in page.status.text()
        assert "Disconnect" in page.program.toolTip()

        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert page.program.isEnabled()
        window.project_tests.active = True
        window.project_tests.changed.emit()
        assert not page.program.isEnabled()
        window.project_tests.active = False
        window.project_tests.changed.emit()
        assert page.program.isEnabled()
    finally:
        window.project_tests.active = False
        window.close()
        qapp.processEvents()


def test_jlink_download_flashes_only_the_selected_probe(qapp, tmp_path, monkeypatch):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        window.show()
        window.show_firmware_tools()
        page = window.firmware_tools
        window.wired.probes = [
            {"serial": "123", "board": "PCA10184"},
            {"serial": "456", "board": "PCA10184"},
        ]
        window.releases.state(page.KEY).release = {"version": "1.0.1+0", "asset": {"id": 1}}
        page.refresh()
        assert not page.program.isEnabled()
        page.probes.setCurrentIndex(0)
        assert page.program.isEnabled()
        downloads, flashed = [], []
        monkeypatch.setattr(window.releases, "download", lambda key: downloads.append(key) or True)
        monkeypatch.setattr(
            window.wired, "flash", lambda serial: flashed.append((serial, window.wired.package))
        )
        path = str(package_file(tmp_path))
        QTest.mouseClick(page.program, Qt.MouseButton.LeftButton)
        assert downloads == [page.KEY]
        window.releases.downloaded.emit("another-board", path)
        assert flashed == []
        page.probes.setCurrentIndex(1)
        window.releases.downloaded.emit(page.KEY, path)
        assert flashed == []
        assert "selection changed" in page.status.text().lower()
        QTest.mouseClick(page.program, Qt.MouseButton.LeftButton)
        window.releases.downloaded.emit(page.KEY, path)
        assert flashed == [("456", path)]
    finally:
        window.close()
        qapp.processEvents()


def test_wired_flash_accepts_no_checkbox_and_keeps_connection_guard(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    from nodelink.ui.firmware import WiredFlasher

    blocked = [""]
    runner = WiredFlasher(guard=lambda: blocked[0])
    runner.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    executable = tmp_path / "nrfutil.exe"
    executable.write_bytes(b"fixture - never executed")
    runner.executable = str(executable)
    runner.package = str(package_file(tmp_path))
    runner.probes = [{"serial": "123", "board": "PCA10184"}]
    started = []
    monkeypatch.setattr(runner.process, "start", lambda: started.append(runner.process.arguments()))
    runner.flash("123")
    assert len(started) == 1
    assert started[0][-2:] == ["123", runner.package]
    runner.active = False
    blocked[0] = "Disconnect boards first."
    with pytest.raises(ValueError, match="Disconnect"):
        runner.flash("123")
    assert len(started) == 1
