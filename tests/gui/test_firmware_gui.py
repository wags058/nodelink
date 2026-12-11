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

def test_initial_flash_is_reachable_without_ble_and_requires_ack(qapp, tmp_path):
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
        assert not page.program.isEnabled()
        page.ack.setChecked(True)
        assert page.program.isEnabled()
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
    info = SessionInfo(device, SessionStatus.CONNECTED, frozenset({"firmware.info"}),
                       ("firmware.info",), (SMP_SERVICE,))
    try:
        controller.session_changed.emit(info)
        controller.state_changed.emit(device.id, "firmware.info", FirmwareInfo("lumaseq", TARGET, "1.0.0+0"))
        panel = window.workspaces[device.id].panels["firmware"]
        assert panel.check.isEnabled()
        assert "1.0.0" in panel.identity.text()
        controller.firmware.record({"device_id": device.id, "phase": "reconnect", "message": "Reconnecting...",
                                    "active": True, "cancellable": False, "progress": 100})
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
