import pytest

from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController

pytestmark = pytest.mark.gui


def make_panel(context, parent):
    return FeaturePanel(parent)


@pytest.mark.parametrize("offline", [False, True])
def test_custom_feature_declares_offline_access_without_shell_changes(qapp, offline):
    controller = FakeController()
    feature = FeatureDefinition(
        "custom_results", "Custom results", make_panel, available_offline=offline
    )
    window = MainWindow(controller, [feature])
    device = FakeTransport().devices[0]
    window.show()
    try:
        controller.session_changed.emit(SessionInfo(device, SessionStatus.CONNECTED))
        window.select_device(device.id)
        assert window.tabs.tabData(0) == feature.id
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert window.tabs.count() == int(offline)
        if offline:
            assert window.tabs.tabData(0) == feature.id
            assert window.pages.currentWidget() is window.workspaces[device.id]
        else:
            assert window.pages.currentWidget() is window.connections
        controller.session_changed.emit(SessionInfo(device, SessionStatus.CONNECTED))
        window.select_device(device.id)
        assert window.tabs.tabData(0) == feature.id
    finally:
        window.close()
        qapp.processEvents()


@pytest.mark.parametrize(
    "method, page_name, title",
    [
        ("show_settings", "settings_page", "Settings"),
        ("show_project_tests", "project_tests_page", "Automated tests"),
        ("show_firmware_tools", "firmware_tools", "J-Link Firmware"),
    ],
)
def test_background_reconnect_keeps_global_navigation(qapp, method, page_name, title):
    controller = FakeController()
    window = MainWindow(controller, [FeatureDefinition("example", "Example", make_panel)])
    device = FakeTransport().devices[0]
    window.show()
    try:
        getattr(window, method)()
        for status in (
            SessionStatus.CONNECTED,
            SessionStatus.DISCONNECTED,
            SessionStatus.CONNECTED,
        ):
            controller.session_changed.emit(SessionInfo(device, status))
            assert window.pages.currentWidget() is getattr(window, page_name)
            assert window.device_title.text() == title
            assert window.context_header.isVisible()
            assert not window.tabs.isVisible()
            assert not window.connection_status.isVisible()
        window.show_connections()
        assert window.pages.currentWidget() is window.connections
        assert not window.context_header.isVisible()
        assert not window.sidebar.settings_button.isChecked()
    finally:
        window.close()
        qapp.processEvents()
