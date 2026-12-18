import csv
import importlib.util
import math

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
    controller.session_changed.emit(
        SessionInfo(
            device,
            SessionStatus.CONNECTED,
            frozenset({"lumaseq.state", "lumaseq.commands", "board.monitor"}),
            ("lumaseq",),
        )
    )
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
            writer.writerow(
                (
                    "session",
                    device_id,
                    i,
                    i * 1000,
                    25 + math.sin(i / 10),
                    3 + 0.003 * math.sin(i / 7),
                    -65 + i % 7,
                )
            )
    return path


@pytest.mark.parametrize("dependency_problem", ["", "Optional AI packages are unavailable."])
def test_recording_routes_only_its_board_and_finishes_on_disconnect(
    qapp, tmp_path, monkeypatch, dependency_problem
):
    monkeypatch.setattr(AiStore, "dependency_problem", staticmethod(lambda: dependency_problem))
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
        assert len(saved) == 1 and saved[0].values == (25.0, 3.0, -65.0)
        assert not list(tmp_path.rglob("*.part"))
        assert not panel.train_button.isEnabled()
        if dependency_problem:
            assert panel.train_readiness.text() == dependency_problem
        else:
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
            "1  Data",
            "2  Model",
            "3  Train",
            "4  Evaluate",
            "5  Live",
        ]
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
        restored = AiStore(root=store.root)
        try:
            recovered = restored.state(device.id)
            assert recovered.folder == exported
            assert recovered.report["threshold"] == state.report["threshold"]
            assert len(recovered.recordings) == 1
            assert recovered.recordings[0]["duration_ms"] == 179000
            assert not recovered.connected and restored.live_device is None
        finally:
            restored.shutdown()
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


def test_saved_recording_selection_restores_and_clear_stays_cleared(qapp, tmp_path):
    root = tmp_path / "ai"
    path = recording(tmp_path / "normal.csv", "a")
    store = AiStore(root=root)
    store.import_recordings("a", [path])
    restored = AiStore(root=root)
    assert len(restored.state("a").recordings) == 1
    assert restored.state("a").recordings[0]["complete"] == 180
    assert restored.state("a").recordings[0]["duration_ms"] == 179000
    restored.clear_recordings("a")
    assert path.exists()
    assert AiStore(root=root).state("a").recordings == []


def test_workspace_restore_skips_missing_or_cross_device_files(qapp, tmp_path):
    import json

    root = tmp_path / "ai"
    path = recording(tmp_path / "normal.csv", "a")
    store = AiStore(root=root)
    store.import_recordings("a", [path])
    foreign = store._workspace_path("b")
    foreign.write_text(
        json.dumps({"version": 1, "recordings": [str(path)], "folder": None}), encoding="utf-8"
    )
    assert AiStore(root=root).state("b").recordings == []
    path.unlink()
    recovered = AiStore(root=root).state("a")
    assert recovered.recordings == []
    assert "unavailable" in recovered.status
    store._workspace_path("a").write_text("{bad json", encoding="utf-8")
    assert "could not be restored" in AiStore(root=root).state("a").status


def test_live_dashboard_never_reports_stale_predictions_as_current(qapp, tmp_path):
    controller = FakeController()
    window = MainWindow(controller, load_extensions()[2])
    window.ai.root = tmp_path / "ai"
    device = FakeTransport().devices[0]
    try:
        panel = connect(window, controller, device)
        window.show()
        open_ai(window, device)
        state = window.ai.state(device.id)
        example = [[25.0, 3.0, -65.0]] * 30
        state.folder = tmp_path
        state.report = {
            "threshold": 1.0,
            "window_counts": [60, 30, 30],
            "parameters": 6434,
            "test_mse": 0.2,
            "test_mae": 0.1,
            "test_flagged_fraction": 0.0,
            "baseline_flagged_fraction": 0.05,
            "training_seconds": 1.0,
            "preliminary": False,
            "test_errors": [0.1, 0.2, 0.3],
            "example_actual": example,
            "example_reconstructed": example,
        }
        panel.refresh()
        assert "Saved test example" in panel.prediction_chart.caption
        assert len(panel.prediction_chart.series) == 2
        for i in range(30):
            controller.state_changed.emit(
                device.id, "board.monitor", BoardSample(25, 3, -65, i, i * 1000)
            )
        window.ai.live_device = device.id
        state.prediction = {
            "score": 0.4,
            "channel_errors": [0.1, 0.2, 0.3],
            "actual": example,
            "reconstructed": example,
        }
        panel.refresh()
        assert "Last scored window" in panel.prediction_chart.caption
        assert panel.live_label.text() == "Familiar pattern"
        assert panel.score_dial.ratio == pytest.approx(0.4)
        assert panel.flag_rate.value.text() == "0.0%"
        assert panel.results.rowCount() == 8
        state.last_received -= 10
        panel.refresh()
        assert panel.score_dial.ratio is None
        assert panel.live_label.text() == "Waiting for fresh telemetry"
        controller.session_changed.emit(SessionInfo(device, SessionStatus.DISCONNECTED))
        assert panel.score_dial.ratio is None
        assert panel.live_label.text() == "Board offline"
    finally:
        window.close()
        qapp.processEvents()
