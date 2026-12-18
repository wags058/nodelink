"""Exercise GUI commands over BLE and restore the board's original settings."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionStatus
from nodelink.protocols.lumaseq import (
    SequencerMode,
    encode_interval,
    encode_mode,
    encode_running,
)
from nodelink.transports.ble import BleConnection
from nodelink.ui.controller import AppController
from nodelink.ui.window import MainWindow
from tests.hardware.test_gui_live import StateCapture, wait_for

pytestmark = pytest.mark.hardware


def test_gui_commands_notifications_and_reconnect(qapp, request, monkeypatch):
    successful_writes = []
    original_write = BleConnection.write

    async def record_write(connection, channel, payload):
        await original_write(connection, channel, payload)
        successful_writes.append(bytes(payload))

    monkeypatch.setattr(BleConnection, "write", record_write)
    address = request.config.getoption("--device")
    transports, profiles, features = load_extensions()
    controller = AppController(transports, profiles)
    window = MainWindow(controller, features)
    capture = StateCapture()
    controller.state_changed.connect(capture.receive)
    original = None
    device_id = None
    window.show()

    def connected():
        info = window.sessions.get(device_id)
        return info is not None and info.status == SessionStatus.CONNECTED

    def connect_selected():
        capture.value = None
        controller.connect_device(device_id)
        wait_for(lambda: connected() and capture.value is not None)
        return window.workspaces[device_id].panels["lumaseq"]

    def wait_fields(mode, running, interval):
        wait_for(
            lambda: capture.value is not None and capture.value.fields == (mode, running, interval)
        )

    try:
        controller.scan()

        def selected_id():
            return next(
                (
                    device.id
                    for device in window.connections.devices.values()
                    if device.address.casefold() == address.casefold()
                ),
                None,
            )

        wait_for(lambda: selected_id() is not None)
        device_id = selected_id()
        window.connections.device_combo.setCurrentIndex(
            window.connections.device_combo.findData(device_id)
        )
        wait_for(lambda: window.connections.connect_button.isEnabled())
        QTest.mouseClick(window.connections.connect_button, Qt.MouseButton.LeftButton)
        wait_for(lambda: capture.value is not None)
        original = capture.value
        panel = window.workspaces[device_id].panels["lumaseq"]
        window.tabs.setCurrentIndex(1)

        if original.running:
            QTest.mouseClick(panel.controls.stop_button, Qt.MouseButton.LeftButton)
            wait_for(lambda: successful_writes and successful_writes[-1] == encode_running(False))
        wait_fields(original.mode, False, original.interval_ms)
        wait_for(lambda: panel.controls.start_button.isEnabled())

        def select_other_settings(mode, interval):
            next_mode = SequencerMode.PAIRS if mode == SequencerMode.CHASE else SequencerMode.CHASE
            next_interval = interval + 100 if interval < 1000 else interval - 100
            QTest.keyClick(
                panel.controls.mode_combo,
                Qt.Key.Key_Down if mode == SequencerMode.CHASE else Qt.Key.Key_Up,
            )
            QTest.keyClick(
                panel.controls.speed_combo,
                Qt.Key.Key_Down if interval < 1000 else Qt.Key.Key_Up,
            )
            return next_mode, next_interval

        def apply_and_check(mode, interval):
            before = len(successful_writes)
            QTest.mouseClick(panel.controls.start_button, Qt.MouseButton.LeftButton)
            wait_fields(mode, True, interval)
            assert panel.waveform.model.state.fields == (mode, True, interval)
            wait_for(lambda: len(successful_writes) >= before + 3)
            assert successful_writes[before : before + 3] == [
                encode_mode(mode),
                encode_interval(interval),
                encode_running(True),
            ]

        before = len(successful_writes)
        target_mode, target_interval = select_other_settings(original.mode, original.interval_ms)
        QTest.qWait(100)
        assert len(successful_writes) == before
        wait_fields(original.mode, False, original.interval_ms)
        assert panel.waveform.model.state.fields == (original.mode, False, original.interval_ms)
        assert panel.mode_label.text() == (
            "Chase" if original.mode == SequencerMode.CHASE else "Alternating pairs"
        )
        assert panel.interval_label.text() == f"{original.interval_ms} ms"
        apply_and_check(target_mode, target_interval)

        # While running, pending dropdown choices still send nothing until Start.
        before = len(successful_writes)
        old_mode, old_interval = target_mode, target_interval
        target_mode, target_interval = select_other_settings(old_mode, old_interval)
        QTest.qWait(100)
        assert len(successful_writes) == before
        wait_fields(old_mode, True, old_interval)
        assert panel.waveform.model.state.fields == (old_mode, True, old_interval)
        assert panel.running_label.text() == "Running"
        apply_and_check(target_mode, target_interval)

        # Repeated Start is accepted even when all selected settings are unchanged.
        apply_and_check(target_mode, target_interval)

        QTest.mouseClick(window.sidebar.disconnect_button, Qt.MouseButton.LeftButton)
        wait_for(lambda: window.sessions[device_id].status == SessionStatus.DISCONNECTED)
        assert not panel.controls.mode_combo.isEnabled()
        assert panel.interval_label.text() == "--"
        assert panel.waveform.model.state is None
        assert not panel.waveform.timer.isActive()

        capture.value = None
        QTest.mouseClick(window.sidebar.reconnect_button, Qt.MouseButton.LeftButton)
        wait_for(lambda: connected() and capture.value is not None)
        wait_fields(target_mode, True, target_interval)
        new_panel = window.workspaces[device_id].panels["lumaseq"]
        assert new_panel is not panel
        assert new_panel.waveform.model.state.fields == (target_mode, True, target_interval)
        assert new_panel.controls.speed_combo.currentData() == target_interval
        assert new_panel.controls.stop_button.isEnabled()
    finally:
        try:
            if original is not None:
                if not connected():
                    wait_for(
                        lambda: (
                            window.sessions[device_id].status
                            in (SessionStatus.DISCONNECTED, SessionStatus.FAILED)
                        )
                    )
                    connect_selected()
                controller.send_command(device_id, "lumaseq", encode_mode(original.mode))
                wait_for(lambda: capture.value.mode == original.mode)
                controller.send_command(device_id, "lumaseq", encode_interval(original.interval_ms))
                wait_for(lambda: capture.value.interval_ms == original.interval_ms)
                controller.send_command(device_id, "lumaseq", encode_running(original.running))
                wait_fields(original.mode, original.running, original.interval_ms)
        finally:
            window.close()
            wait_for(lambda: controller.is_stopped)
            qapp.processEvents()
