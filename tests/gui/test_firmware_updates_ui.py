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

pytestmark = pytest.mark.gui


def board(window, controller):
    device = FakeTransport().devices[0]
    controller.session_changed.emit(
        SessionInfo(
            device,
            SessionStatus.CONNECTED,
            frozenset({"firmware.info", "lumaseq.state", "lumaseq.commands"}),
            ("firmware.info", "lumaseq"),
            (SMP_SERVICE,),
        )
    )
    controller.state_changed.emit(
        device.id, "firmware.info", FirmwareInfo("lumaseq", TARGET, "1.0.0+0")
    )
    window.select_device(device.id)
    index = next(i for i in range(window.tabs.count()) if window.tabs.tabData(i) == "firmware")
    window.tabs.setCurrentIndex(index)
    return device, window.workspaces[device.id].panels["firmware"]


def test_two_button_update_flow_has_no_file_picker(qapp, monkeypatch):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        device, panel = board(window, controller)
        assert not hasattr(panel, "choose")
        assert panel.check.isEnabled() and not panel.update.isEnabled()
        assert not panel.details.body.isVisible()
        assert not panel.cancel.isVisible()
        calls = []

        def check(key, installed):
            calls.append((key, installed))
            state = window.releases.state(key)
            state.release = {"version": "1.0.1+0", "asset": {"id": 1}}
            state.message = "Update available."
            window.releases.changed.emit(key)

        monkeypatch.setattr(window.releases, "check", check)
        QTest.mouseClick(panel.check, Qt.MouseButton.LeftButton)
        assert calls == [(device.id, "1.0.0+0")]
        assert panel.update.isEnabled()

        def download(key):
            window.releases.downloaded.emit(key, "verified-package.nlfw")
            return True

        monkeypatch.setattr(window.releases, "download", download)
        controller.update_firmware = lambda *args: calls.append(("update", *args))
        QTest.mouseClick(panel.update, Qt.MouseButton.LeftButton)
        assert calls[-1] == ("update", device.id, "verified-package.nlfw")
        controller.state_changed.emit(
            device.id, "firmware.info", FirmwareInfo("lumaseq", TARGET, "1.0.1+0")
        )
        assert not panel.update.isEnabled()
        assert panel.status.text() == "Selected version is already installed."
    finally:
        window.close()
        qapp.processEvents()


def test_tests_are_sidebar_only_and_wired_advanced_is_collapsed(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.show()
    try:
        device, panel = board(window, controller)
        assert "automated_tests" not in window.workspaces[device.id].panels
        assert all(window.tabs.tabData(i) != "automated_tests" for i in range(window.tabs.count()))
        QTest.mouseClick(window.sidebar.tests_button, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.project_tests_page
        QTest.mouseClick(window.sidebar.firmware_button, Qt.MouseButton.LeftButton)
        assert window.device_title.text() == "J-Link Firmware"
        assert window.sidebar.firmware_button.text() == "J-Link Firmware"
        assert not window.firmware_tools.advanced.isVisible()
        assert not window.firmware_tools.details.body.isVisible()
    finally:
        window.close()
        qapp.processEvents()


def test_download_completion_cannot_update_a_disconnected_board(qapp):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    try:
        device, panel = board(window, controller)
        panel.pending_update = True
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        window.releases.downloaded.emit(device.id, "verified.nlfw")
        assert controller.calls == []
    finally:
        window.close()
        qapp.processEvents()


@pytest.mark.parametrize(
    "cancelled, worker_error, exit_code, succeeds",
    [
        (False, "", 0, True),
        (True, "", 0, False),
        (False, "Download failed.", 0, False),
        (False, "", 1, False),
    ],
)
def test_download_completion_only_signals_a_successful_request(
    qapp,
    tmp_path,
    cancelled,
    worker_error,
    exit_code,
    succeeds,
):
    import json
    from types import SimpleNamespace

    from nodelink.ui.processes import JsonLineReader
    from nodelink.ui.releases import ReleaseDownloads

    downloads = ReleaseDownloads(root=tmp_path)
    received = []
    downloads.downloaded.connect(lambda *args: received.append(args))
    manifest = tmp_path / "request.json"
    manifest.write_text("{}", encoding="utf-8")
    event = {"path": "verified-package.nlfw"}
    if worker_error:
        event["error"] = worker_error
    payload = json.dumps(event).encode() + b"\n"
    process = SimpleNamespace(
        readAllStandardOutput=lambda: payload,
        deleteLater=lambda: None,
        kill=lambda: None,
    )
    downloads.state("board").active = True
    downloads.jobs["board"] = {
        "process": process,
        "manifest": manifest,
        "events": JsonLineReader(),
        "result": None,
        "path": "",
        "error": "",
    }
    if cancelled:
        # Cancel can arrive after the child exits but before Qt delivers finished.
        downloads.cancel("board")
    downloads._finished("board", exit_code)
    assert received == ([("board", "verified-package.nlfw")] if succeeds else [])
    assert not downloads.state("board").active
    assert not downloads.jobs and not manifest.exists()
    if cancelled:
        assert "cancelled" in downloads.state("board").message.lower()
