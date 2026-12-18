"""Exercise the actual Qt bridge and window against a selected BLE board."""

import time

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Slot

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionStatus
from nodelink.protocols.lumaseq import SequencerMode
from nodelink.ui.controller import AppController
from nodelink.ui.window import MainWindow

pytestmark = pytest.mark.hardware


def wait_for(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Timed out waiting for the selected physical board")
        QCoreApplication.processEvents()
        time.sleep(0.01)


class StateCapture(QObject):
    def __init__(self):
        super().__init__()
        self.value = None

    @Slot(str, str, object)
    def receive(self, device_id, profile_id, state):
        if profile_id == "lumaseq":
            self.value = state


def test_live_board_state_reaches_gui(qapp, request):
    address = request.config.getoption("--device")
    transports, profiles, features = load_extensions()
    controller = AppController(transports, profiles)
    window = MainWindow(controller, features)
    capture = StateCapture()
    controller.state_changed.connect(capture.receive)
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
        controller.connect_device(device_id)
        wait_for(lambda: capture.value is not None)
        panel = window.workspaces[device_id].panels["lumaseq"]
        expected_mode = (
            "Chase" if capture.value.mode == SequencerMode.CHASE else "Alternating pairs"
        )
        assert panel.mode_label.text() == expected_mode
        assert panel.interval_label.text() == f"{capture.value.interval_ms} ms"
        assert panel.running_label.text() == ("Running" if capture.value.running else "Stopped")
        controller.disconnect_device(device_id)
        wait_for(lambda: window.sessions[device_id].status == SessionStatus.DISCONNECTED)
        assert panel.interval_label.text() == "--"
    finally:
        window.close()
        wait_for(lambda: controller.is_stopped)
        qapp.processEvents()
