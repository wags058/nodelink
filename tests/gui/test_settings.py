import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.ui.preferences import AppPreferences
from nodelink.ui.theme import DARK, LIGHT, apply_theme
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController

pytestmark = pytest.mark.gui


@pytest.fixture
def settings_window(qapp, tmp_path):
    old_theme = qapp.property("nodelinkTheme") or "light"
    preferences = AppPreferences(
        QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    )
    apply_theme(qapp, "light")
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2], preferences=preferences)
    window.show()
    qapp.processEvents()
    try:
        yield window, controller, preferences
    finally:
        window.close()
        qapp.processEvents()
        apply_theme(qapp, old_theme)


def test_bottom_settings_button_opens_global_preferences_without_a_board(settings_window):
    window, controller, preferences = settings_window
    assert window.sidebar.settings_button.y() > window.sidebar.disconnect_button.y()
    QTest.mouseClick(window.sidebar.settings_button, Qt.MouseButton.LeftButton)
    assert window.pages.currentWidget() is window.settings_page
    assert window.sidebar.settings_button.isChecked()
    assert window.tabs.isHidden()
    assert controller.calls == []
    QTest.mouseClick(window.sidebar.add_button, Qt.MouseButton.LeftButton)
    assert window.pages.currentWidget() is window.connections
    assert not window.sidebar.settings_button.isChecked()


def test_mode_selector_changes_entire_application_and_persists(qapp, settings_window):
    window, controller, preferences = settings_window
    QTest.mouseClick(window.sidebar.settings_button, Qt.MouseButton.LeftButton)
    combo = window.settings_page.theme_combo
    assert combo.currentData() == "light"
    QTest.keyClick(combo, Qt.Key.Key_Down)
    assert preferences.theme == "dark"
    assert qapp.property("nodelinkTheme") == "dark"
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == DARK["window"]
    assert qapp.palette().color(QPalette.ColorRole.Text).name() == DARK["text"]
    assert not window.grab().isNull()
    QTest.keyClick(combo, Qt.Key.Key_Up)
    assert preferences.theme == "light"
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == LIGHT["window"]
    assert controller.calls == []


def test_settings_preserve_pending_controls_and_device_feature_selection(qapp, settings_window):
    window, controller, preferences = settings_window
    a, b = FakeTransport().devices
    for device in (a, b):
        controller.session_changed.emit(
            SessionInfo(
                device,
                SessionStatus.CONNECTED,
                frozenset({"lumaseq.state", "lumaseq.commands"}),
                ("lumaseq",),
            )
        )
    initial = SequencerState(SequencerMode.CHASE, True, 200, 1)
    controller.state_changed.emit(a.id, "lumaseq", initial)
    window.select_device(a.id)
    window.tabs.setCurrentIndex(1)
    panel = window.workspaces[a.id].panels["lumaseq"]
    QTest.keyClick(panel.controls.mode_combo, Qt.Key.Key_Down)
    assert panel.waveform.timer.isActive()

    QTest.mouseClick(window.sidebar.settings_button, Qt.MouseButton.LeftButton)
    assert not panel.waveform.timer.isActive()
    QTest.keyClick(window.settings_page.theme_combo, Qt.Key.Key_Down)
    reported = SequencerState(SequencerMode.CHASE, True, 500, 2)
    controller.state_changed.emit(a.id, "lumaseq", reported)
    controller.session_changed.emit(SessionInfo(b, SessionStatus.DISCONNECTED))
    assert window.pages.currentWidget() is window.settings_page
    assert window.workspaces[a.id].panels["lumaseq"] is panel
    assert panel.controls.mode_combo.currentData() == int(SequencerMode.PAIRS)
    assert panel.waveform.model.state == reported
    assert controller.calls == []

    item = window.sidebar.device_list.currentItem()
    QTest.mouseClick(
        window.sidebar.device_list.viewport(),
        Qt.MouseButton.LeftButton,
        pos=window.sidebar.device_list.visualItemRect(item).center(),
    )
    assert window.pages.currentWidget() is window.workspaces[a.id]
    assert window.tabs.tabText(window.tabs.currentIndex()) == "LumaSeq"
    assert panel.waveform.timer.isActive()
    assert not window.sidebar.settings_button.isChecked()


def test_background_connection_and_disconnect_do_not_replace_settings(settings_window):
    window, controller, preferences = settings_window
    window.show_settings()
    a = FakeTransport().devices[0]
    controller.session_changed.emit(SessionInfo(a, SessionStatus.CONNECTED))
    assert window.pages.currentWidget() is window.settings_page
    assert window.selected_device_id == a.id
    controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
    assert window.pages.currentWidget() is window.settings_page
    assert window.tabs.isHidden()


def test_saved_dark_mode_is_loaded_by_new_window(qapp, settings_window):
    window, controller, preferences = settings_window
    window.show_settings()
    QTest.keyClick(window.settings_page.theme_combo, Qt.Key.Key_Down)
    window.close()
    qapp.processEvents()
    apply_theme(qapp, "light")
    reopened_preferences = AppPreferences(
        QSettings(preferences.settings.fileName(), QSettings.Format.IniFormat)
    )
    other_controller = FakeController()
    reopened = MainWindow(other_controller, load_extensions()[2], preferences=reopened_preferences)
    try:
        assert qapp.property("nodelinkTheme") == "dark"
        assert reopened.settings_page.theme_combo.currentData() == "dark"
        assert other_controller.calls == []
    finally:
        reopened.close()
        qapp.processEvents()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_each_theme_renders_connection_and_settings_pages(qapp, settings_window, theme):
    window, controller, preferences = settings_window
    window.set_theme(theme)
    window.show_connections()
    assert not window.grab().isNull()
    window.show_settings()
    assert not window.grab().isNull()
    assert window.settings_page.window() is window
