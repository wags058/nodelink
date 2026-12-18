import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.ui.releases import ReleaseDownloads
from nodelink.ui.window import MainWindow
from tests.gui.test_firmware_updates_ui import board
from tests.gui.test_window import FakeController

pytestmark = pytest.mark.gui


def catalog(downloads, key):
    state = downloads.state(key)
    state.releases = [
        {"version": "1.0.2+0", "asset": {"id": 2}, "message": "You're up to date."},
        {"version": "1.0.1+0", "asset": {"id": 1}, "message": "Earlier firmware selected."},
    ]
    state.release = state.releases[0]
    downloads.changed.emit(key)
    return state


def test_ota_dropdown_routes_downgrade_and_upgrade(qapp, monkeypatch):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        device, panel = board(window, controller)
        controller.firmware.state(device.id).version = "1.0.2+0"
        state = catalog(window.releases, device.id)
        assert panel.versions.count() == 2
        assert panel.versions.currentData() == "1.0.2+0"
        assert not panel.update.isEnabled()
        panel.versions.setCurrentIndex(panel.versions.findData("1.0.1+0"))
        assert state.release["version"] == "1.0.1+0"
        assert panel.update.isEnabled()
        assert panel.update.text() == "Downgrade firmware"
        calls = []
        controller.update_firmware = lambda *args: calls.append(args)

        def download(key):
            assert state.release["version"] == "1.0.1+0"
            window.releases.downloaded.emit(key, "older-verified.nlfw")
            return True

        monkeypatch.setattr(window.releases, "download", download)
        QTest.mouseClick(panel.update, Qt.MouseButton.LeftButton)
        assert calls == [(device.id, "older-verified.nlfw")]
        controller.firmware.state(device.id).version = "1.0.1+0"
        panel.versions.setCurrentIndex(panel.versions.findData("1.0.2+0"))
        assert panel.update.isEnabled()
        assert panel.update.text() == "Update firmware"
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert not panel.update.isEnabled()
    finally:
        window.close()
        qapp.processEvents()


def test_wired_dropdown_downloads_the_selected_older_version(qapp, monkeypatch):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        window.show_firmware_tools()
        page = window.firmware_tools
        window.wired.probes = [{"serial": "123", "board": "PCA10184"}]
        state = catalog(window.releases, page.KEY)
        assert page.versions.currentData() == "1.0.2+0"
        page.versions.setCurrentIndex(page.versions.findData("1.0.1+0"))
        assert page.program.isEnabled()
        calls = []
        monkeypatch.setattr(
            window.wired, "flash", lambda serial: calls.append((serial, window.wired.package))
        )

        def download(key):
            assert state.release["version"] == "1.0.1+0"
            window.releases.downloaded.emit(key, "older-verified.nlfw")
            return True

        monkeypatch.setattr(window.releases, "download", download)
        QTest.mouseClick(page.program, Qt.MouseButton.LeftButton)
        assert calls == [("123", "older-verified.nlfw")]
        state.active = True
        window.releases.changed.emit(page.KEY)
        assert not page.versions.isEnabled()
        assert not page.program.isEnabled()
        assert not window.releases.select_version(page.KEY, "1.0.2+0")
        assert state.release["version"] == "1.0.1+0"
    finally:
        window.releases.state(page.KEY).active = False
        window.close()
        qapp.processEvents()


def test_selection_rejects_unknown_versions_and_invalidates_cached_path(qapp, tmp_path):
    downloads = ReleaseDownloads(root=tmp_path)
    state = catalog(downloads, "board")
    state.path = "previous-version.nlfw"
    assert downloads.select_version("board", "1.0.1+0")
    assert state.path == ""
    with pytest.raises(ValueError, match="published"):
        downloads.select_version("board", "9.9.9+0")


def test_ota_selection_change_after_download_cannot_install_another_version(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        device, panel = board(window, controller)
        catalog(window.releases, device.id)
        panel.pending_update = True
        panel.pending_version = "1.0.1+0"
        calls = []
        controller.update_firmware = lambda *args: calls.append(args)
        window.releases.downloaded.emit(device.id, "older-verified.nlfw")
        assert calls == []
        assert "selection changed" in panel.status.text().lower()
    finally:
        window.close()
        qapp.processEvents()
