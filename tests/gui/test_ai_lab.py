import csv
import importlib.util
import math
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nodelink.ai.data import COLUMNS, load_recording
from nodelink.app import load_extensions
from nodelink.core.contracts import SessionInfo, SessionStatus
from nodelink.protocols.board_monitor import BoardSample
from nodelink.ui.ai import AiStore
from nodelink.ui.theme import apply_theme
from nodelink.ui.window import MainWindow
from tests.fakes import FakeTransport
from tests.gui.test_window import FakeController, qt_wait

pytestmark = pytest.mark.gui


def connect(window, controller, device):
    controller.session_changed.emit(SessionInfo(
        device, SessionStatus.CONNECTED,
        frozenset({"lumaseq.state", "lumaseq.commands", "board.monitor"}), ("lumaseq",),
    ))
    return window.workspaces[device.id].panels["ai_lab"]


def open_ai(window, device):
    window.select_device(device.id)
    index = next(i for i in range(window.tabs.count()) if window.tabs.tabData(i) == "ai_lab")
    window.tabs.setCurrentIndex(index)


def recording(path, device_id, count=180):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for i in range(count):
            writer.writerow(("session", device_id, i, i * 1000,
                             25 + math.sin(i / 10), 3 + .003 * math.sin(i / 7), -65 + i % 7))
    return path


def test_recording_routes_only_its_board_and_finishes_on_disconnect(qapp, tmp_path):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.ai.root = tmp_path
    window.show()
    a, b = FakeTransport().devices
    try:
        panel = connect(window, controller, a)
        connect(window, controller, b)
        open_ai(window, a)
        QTest.mouseClick(panel.record_button, Qt.MouseButton.LeftButton)
        controller.state_changed.emit(b.id, "board.monitor", BoardSample(99, 3.3, -90, 1, 1000))
        controller.state_changed.emit(a.id, "board.monitor", BoardSample(25, 3, -65, 1, 1000))
        controller.session_changed.emit(SessionInfo(a, SessionStatus.DISCONNECTED))
        state = window.ai.state(a.id)
        assert state.recording is None
        assert len(state.recordings) == 1
        saved = load_recording(state.recordings[0]["path"])
        assert len(saved) == 1 and saved[0].values == (25., 3., -65.)
        assert not list(tmp_path.rglob("*.part"))
        assert not panel.train_button.isEnabled()
        assert "150" in panel.train_readiness.text()
        assert window.tabs.tabData(window.tabs.currentIndex()) == "ai_lab"
        assert controller.calls == []
    finally:
        window.close()
        qapp.processEvents()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_course_workflow_pages_render_without_importing_tensorflow(qapp, tmp_path, theme):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.ai.root = tmp_path
    window.show()
    old = qapp.property("nodelinkTheme") or "light"
    a = FakeTransport().devices[0]
    try:
        panel = connect(window, controller, a)
        open_ai(window, a)
        assert [panel.steps.tabText(i) for i in range(panel.steps.count())] == [
            "1  Data", "2  Model", "3  Train", "4  Evaluate", "5  Live"]
        assert panel.epochs.value() == 50
        assert panel.batch_size.value() == 32
        apply_theme(qapp, theme)
        window.resize(860, 560)
        for i in range(panel.steps.count()):
            panel.steps.setCurrentIndex(i)
            qapp.processEvents()
            assert not panel.grab().isNull()
        assert panel.timer.isActive()
        window.show_settings()
        assert not panel.timer.isActive()
    finally:
        window.close()
        qapp.processEvents()
        apply_theme(qapp, old)


def test_recorder_rejects_wrong_device_duplicate_import_and_model_not_ready(qapp, tmp_path):
    store = AiStore(root=tmp_path)
    path = recording(tmp_path / "normal.csv", "a")
    with pytest.raises(ValueError, match="another device"):
        store.import_recordings("b", [path])
    store.import_recordings("a", [path])
    with pytest.raises(ValueError, match="already selected"):
        store.import_recordings("a", [path])
    with pytest.raises(ValueError, match="Connect"):
        store.start_recording("a")
    with pytest.raises(ValueError, match="Train or load"):
        store.start_live("a")
    store.clear_recordings("a")
    assert path.exists()


@pytest.mark.skipif(importlib.util.find_spec("tensorflow") is None, reason="Install the ai extra")
def test_real_keras_training_save_reload_inference_and_missing_data(qapp, tmp_path):
    store = AiStore(root=tmp_path / "ai")
    device = FakeTransport().devices[0]
    path = recording(tmp_path / "normal.csv", device.id)
    try:
        store.import_recordings(device.id, [path])
        store.start_training(device.id, epochs=2, batch_size=32)
        qt_wait(lambda: store.training_device is None, timeout=90)
        state = store.state(device.id)
        assert state.report is not None, state.status + state.summary
        assert len(state.history["loss"]) == 2
        assert state.report["parameters"] == 6434
        assert state.report["window_counts"] == [79, 7, 7]
        assert state.report["preliminary"]
        assert (state.folder / "model.keras").exists()
        assert (state.folder / "training-loss.png").exists()
        exported = store.export_experiment(device.id, tmp_path / "export")
        store.load_experiment(device.id, exported)
        store.on_session(SessionInfo(device, SessionStatus.CONNECTED))
        for i in range(30):
            store.on_state(device.id, "board.monitor", BoardSample(25, 3, -65, i, i * 1000))
        store.start_live(device.id)
        qt_wait(lambda: store.live_ready or store.live_device is None, timeout=60)
        assert store.live_ready, state.status
        # Loading the backend can outlast freshness; a new device sample resumes inference.
        store.on_state(device.id, "board.monitor", BoardSample(25, 3, -65, 30, 30000))
        qt_wait(lambda: state.prediction is not None, timeout=15)
        assert math.isfinite(state.prediction["score"])
        assert len(state.prediction["actual"]) == 30
        store.on_state(device.id, "board.monitor", BoardSample(None, 3, -65, 31, 31000))
        assert state.prediction is None
        assert len(state.rows) == 0
        store.stop_live()
        store.start_training(device.id, epochs=500, batch_size=32)
        store.cancel_training()
        qt_wait(lambda: store.training_device is None, timeout=10)
        assert "cancel" in state.status.lower()
        assert state.folder == exported
    finally:
        store.shutdown()
        qapp.processEvents()
