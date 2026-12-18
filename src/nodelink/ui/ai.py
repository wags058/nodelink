"""GUI-owned recordings and asynchronous experiment/inference processes."""

import csv
import hashlib
import importlib.util
import json
import shutil
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QStandardPaths, Signal, Slot

from nodelink.ai.data import (
    COLUMNS,
    MIN_COMPLETE_SAMPLES,
    WINDOW_SIZE,
    contiguous,
    load_recording,
    sample_row,
    write_row,
)
from nodelink.ai.model import read_experiment
from nodelink.core.contracts import SessionStatus
from nodelink.protocols.board_monitor import TELEMETRY_STALE_SECONDS, BoardSample
from nodelink.ui.processes import JsonLineReader, configure_python_process


@dataclass
class ExperimentState:
    connected: bool = False
    recordings: list = field(default_factory=list)
    recording: object = None
    rows: deque = field(default_factory=lambda: deque(maxlen=WINDOW_SIZE))
    last_received: float | None = None
    history: dict = field(default_factory=lambda: {"loss": [], "val_loss": []})
    summary: str = ""
    status: str = "Record normal behavior to begin."
    folder: Path | None = None
    report: dict | None = None
    prediction: dict | None = None
    scores: deque = field(default_factory=lambda: deque(maxlen=120))


class AiStore(QObject):
    changed = Signal(str)

    def __init__(self, parent=None, *, root=None):
        super().__init__(parent)
        self.root = (
            Path(root)
            if root
            else Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.AppLocalDataLocation
                )
            )
            / "ai"
        )
        self.states = {}
        self.training_device = None
        self.live_device = None
        self.live_ready = False
        self.inflight = None
        self._train_events = JsonLineReader()
        self._live_events = JsonLineReader()
        self._train_result = None
        self._closing = False
        self.train_process = self._process()
        self.live_process = self._process()
        self.train_process.readyReadStandardOutput.connect(self._read_train)
        self.live_process.readyReadStandardOutput.connect(self._read_live)
        self.train_process.readyReadStandardError.connect(self._train_error_output)
        self.live_process.readyReadStandardError.connect(self._live_error_output)
        self.train_process.finished.connect(self._train_finished)
        self.live_process.finished.connect(self._live_finished)
        self.train_process.errorOccurred.connect(self._train_start_error)
        self.live_process.errorOccurred.connect(self._live_start_error)

    def state(self, device_id):
        if device_id not in self.states:
            self.states[device_id] = ExperimentState()
            self._restore_workspace(device_id)
        return self.states[device_id]

    def _workspace_path(self, device_id):
        name = hashlib.sha256(device_id.encode("utf-8")).hexdigest()
        return self.root / "workspaces" / (name + ".json")

    def _restore_workspace(self, device_id):
        path = self._workspace_path(device_id)
        if not path.is_file():
            return
        state = self.states[device_id]
        skipped = False
        try:
            with path.open("rb") as stream:
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Saved workspace is too large.")
            saved = json.loads(raw)
            if not isinstance(saved, dict) or saved.get("version") != 1:
                raise ValueError("Invalid saved workspace.")
            paths = saved.get("recordings", [])
            if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
                raise ValueError("Invalid saved recording selection.")
            identities = set()
            for filename in paths:
                try:
                    rows = load_recording(filename)
                    first = rows[0]
                    if first.device_id != device_id or first.recording_id in identities:
                        raise ValueError("Wrong or duplicate recording.")
                    identities.add(first.recording_id)
                    state.recordings.append(
                        {
                            "path": str(Path(filename).resolve()),
                            "id": first.recording_id,
                            "count": len(rows),
                            "complete": sum(row.complete for row in rows),
                            "duration_ms": rows[-1].uptime_ms - first.uptime_ms,
                        }
                    )
                except (OSError, ValueError):
                    skipped = True
            if saved.get("folder"):
                try:
                    report = read_experiment(saved["folder"])
                    if report["device_id"] != device_id:
                        raise ValueError("Wrong model device.")
                    state.folder, state.report = Path(saved["folder"]), report
                    state.history = report["history"]
                except (OSError, ValueError, TypeError):
                    skipped = True
            state.status = (
                "Saved experiment restored."
                if state.folder
                else "Saved recordings restored."
                if state.recordings
                else "Ready to record normal behavior."
            )
            if skipped:
                state.status += " Some saved files were unavailable; load them again if needed."
        except (OSError, ValueError, TypeError):
            state.status = (
                "Saved selection could not be restored. Load your recordings or experiment."
            )

    def _persist_workspace(self, device_id):
        state = self.states[device_id]
        path = self._workspace_path(device_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            saved = {
                "version": 1,
                "recordings": [r["path"] for r in state.recordings],
                "folder": str(state.folder) if state.folder else None,
            }
            temporary = path.with_suffix(".json.part")
            temporary.write_text(json.dumps(saved, indent=2), encoding="utf-8")
            temporary.replace(path)
        except OSError:
            state.status += " Selection could not be remembered."

    @staticmethod
    def dependency_problem():
        if any(
            importlib.util.find_spec(name) is None for name in ("tensorflow", "numpy", "matplotlib")
        ):
            return "AI packages are missing. Run 'uv sync --extra ai' in the NodeLink repository."
        return ""

    def _process(self):
        process = QProcess(self)
        configure_python_process(
            process,
            environment={
                "TF_CPP_MIN_LOG_LEVEL": "2",
                "CUDA_VISIBLE_DEVICES": "-1",
            },
        )
        return process

    @Slot(object)
    def on_session(self, info):
        state = self.state(info.device.id)
        state.connected = info.status == SessionStatus.CONNECTED
        if not state.connected:
            self.stop_recording(info.device.id)
            state.rows.clear()
            state.last_received = None
            state.prediction = None
            state.scores.clear()
        self.changed.emit(info.device.id)

    @Slot(str, str, object)
    def on_state(self, device_id, profile_id, sample):
        state = self.state(device_id)
        if (
            profile_id != "board.monitor"
            or not isinstance(sample, BoardSample)
            or not state.connected
        ):
            return
        row = sample_row("live", device_id, sample)
        if state.rows:
            previous = state.rows[-1]
            delta = (row.sequence - previous.sequence) & 0xFFFFFFFF
            if delta == 0 or delta >= 0x80000000:
                return
            if not contiguous(previous, row):
                state.rows.clear()
                state.prediction = None
        state.last_received = time.monotonic()
        if state.recording is not None:
            record = state.recording
            captured = sample_row(record["id"], device_id, sample)
            try:
                write_row(record["writer"], captured)
                record["stream"].flush()
                record["count"] += 1
                record["complete"] += int(captured.complete)
                if record.get("first_uptime_ms") is None:
                    record["first_uptime_ms"] = captured.uptime_ms
                record["last_uptime_ms"] = captured.uptime_ms
            except OSError as exc:
                state.recording = None
                try:
                    record["stream"].close()
                except OSError:
                    pass
                state.status = "Recording stopped after a file error: " + str(exc)
        if row.complete:
            state.rows.append(row)
        else:
            state.rows.clear()
            state.prediction = None
        self._request_live()
        self.changed.emit(device_id)

    def start_recording(self, device_id):
        state = self.state(device_id)
        if not state.connected:
            raise ValueError("Connect the board before recording.")
        if state.recording is not None:
            return
        folder = self.root / "recordings"
        folder.mkdir(parents=True, exist_ok=True)
        identity = uuid4().hex
        path = folder / (datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + identity[:8] + ".csv")
        stream = path.with_suffix(".csv.part").open("w", encoding="utf-8", newline="")
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        state.recording = {
            "id": identity,
            "path": path,
            "stream": stream,
            "writer": writer,
            "count": 0,
            "complete": 0,
            "first_uptime_ms": None,
            "last_uptime_ms": None,
        }
        state.status = "Recording normal behavior. Stop recording before training."
        self.changed.emit(device_id)

    def stop_recording(self, device_id):
        state = self.state(device_id)
        record = state.recording
        if record is None:
            return
        state.recording = None
        try:
            record["stream"].close()
        except OSError as exc:
            state.status = "Could not finalize recording: " + str(exc)
            self.changed.emit(device_id)
            return
        partial = record["path"].with_suffix(".csv.part")
        if record["count"]:
            partial.replace(record["path"])
            state.recordings.append(
                {
                    "path": str(record["path"]),
                    "id": record["id"],
                    "count": record["count"],
                    "complete": record["complete"],
                    "duration_ms": record["last_uptime_ms"] - record["first_uptime_ms"],
                }
            )
            state.status = f"Saved {record['count']} samples ({record['complete']} complete)."
        else:
            partial.unlink(missing_ok=True)
            state.status = "Recording stopped without receiving any samples."
        self._persist_workspace(device_id)
        self.changed.emit(device_id)

    def import_recordings(self, device_id, paths):
        state = self.state(device_id)
        pending, identities = [], {r["id"] for r in state.recordings}
        for path in paths:
            rows = load_recording(path)
            if rows[0].device_id != device_id:
                raise ValueError("This recording belongs to another device.")
            if rows[0].recording_id in identities:
                raise ValueError("That recording is already selected.")
            identities.add(rows[0].recording_id)
            pending.append(
                {
                    "path": str(Path(path).resolve()),
                    "id": rows[0].recording_id,
                    "count": len(rows),
                    "complete": sum(row.complete for row in rows),
                    "duration_ms": rows[-1].uptime_ms - rows[0].uptime_ms,
                }
            )
        state.recordings.extend(pending)
        state.status = f"Loaded {len(pending)} normal recording(s)."
        self._persist_workspace(device_id)
        self.changed.emit(device_id)

    def clear_recordings(self, device_id):
        state = self.state(device_id)
        if state.recording is not None or self.training_device == device_id:
            raise ValueError("Stop recording/training before clearing the selection.")
        state.recordings.clear()
        state.status = "Recording selection cleared. Saved files are retained."
        self._persist_workspace(device_id)
        self.changed.emit(device_id)

    def start_training(self, device_id, *, epochs=50, batch_size=32):
        state = self.state(device_id)
        if self.training_device is not None:
            raise ValueError("Another experiment is already training.")
        if self.dependency_problem():
            raise ValueError(self.dependency_problem())
        if state.recording is not None:
            raise ValueError("Stop recording before training.")
        if sum(r["complete"] for r in state.recordings) < MIN_COMPLETE_SAMPLES:
            raise ValueError(
                f"Record or load at least {MIN_COMPLETE_SAMPLES} complete normal samples."
            )
        if not 1 <= epochs <= 500 or not 1 <= batch_size <= 256:
            raise ValueError("Training settings are out of range.")
        self.stop_live()
        models = self.root / "models"
        models.mkdir(parents=True, exist_ok=True)
        output = Path(
            tempfile.mkdtemp(
                prefix=datetime.now().strftime("experiment-%Y%m%d-%H%M%S-"), dir=models
            )
        )
        spec = {
            "paths": [r["path"] for r in state.recordings],
            "output": str(output),
            "epochs": epochs,
            "batch_size": batch_size,
        }
        manifest = output / "training-request.json"
        manifest.write_text(json.dumps(spec), encoding="utf-8")
        state.history = {"loss": [], "val_loss": []}
        state.summary = ""
        state.status = "Preparing data and loading Keras..."
        self.training_device = device_id
        self._train_result = None
        self._train_events.reset()
        self.train_process.setArguments(["-m", "nodelink.ai.worker", "train", str(manifest)])
        self.train_process.start()
        self.changed.emit(device_id)

    def cancel_training(self):
        if self.training_device is not None:
            self.state(self.training_device).status = "Training cancelled."
            self.train_process.kill()

    def load_experiment(self, device_id, folder):
        report = read_experiment(folder)
        if report.get("device_id") != device_id:
            raise ValueError("This experiment was trained for another device.")
        self.stop_live()
        state = self.state(device_id)
        state.folder, state.report = Path(folder), report
        state.history = report["history"]
        state.status = "Experiment loaded. Start live analysis when connected."
        self._persist_workspace(device_id)
        self.changed.emit(device_id)

    def export_experiment(self, device_id, parent_folder):
        state = self.state(device_id)
        if state.folder is None:
            raise ValueError("Train or load an experiment first.")
        destination = Path(parent_folder) / ("nodelink-experiment-" + uuid4().hex[:8])
        shutil.copytree(state.folder, destination)
        return destination

    def start_live(self, device_id):
        state = self.state(device_id)
        if state.folder is None:
            raise ValueError("Train or load an experiment first.")
        if not state.connected:
            raise ValueError("Connect the board before live analysis.")
        if self.training_device is not None:
            raise ValueError("Wait for training to finish.")
        if self.dependency_problem():
            raise ValueError(self.dependency_problem())
        self.stop_live()
        self.live_device, self.live_ready, self.inflight = device_id, False, None
        state.prediction = None
        state.scores.clear()
        state.status = "Loading the trained model..."
        self._live_events.reset()
        self.live_process.setArguments(["-m", "nodelink.ai.worker", "serve", str(state.folder)])
        self.live_process.start()
        self.changed.emit(device_id)

    def stop_live(self):
        previous = self.live_device
        self.live_device, self.live_ready, self.inflight = None, False, None
        if self.live_process.state() != QProcess.ProcessState.NotRunning:
            self.live_process.kill()
            self.live_process.waitForFinished(1000)
        if previous is not None:
            state = self.state(previous)
            state.prediction = None
            state.status = "Live analysis stopped."
            self.changed.emit(previous)

    def _request_live(self):
        if self.live_device is None or not self.live_ready or self.inflight is not None:
            return
        state = self.state(self.live_device)
        if not state.connected or len(state.rows) != WINDOW_SIZE:
            return
        if (
            state.last_received is None
            or time.monotonic() - state.last_received > TELEMETRY_STALE_SECONDS
        ):
            return
        sequence = state.rows[-1].sequence
        request = {"sequence": sequence, "values": [row.values for row in state.rows]}
        self.inflight = sequence
        self.live_process.write((json.dumps(request) + "\n").encode())

    @Slot()
    def _read_train(self):
        for event in self._train_events.feed(bytes(self.train_process.readAllStandardOutput())):
            if self.training_device is None:
                continue
            state = self.state(self.training_device)
            kind = event.get("event")
            if kind == "epoch":
                for key in ("loss", "val_loss"):
                    state.history[key].append(event[key])
                state.status = f"Epoch {event['epoch']}/{event['epochs']} - MSE {event['loss']:.6f}"
            elif kind == "summary":
                state.summary = event["text"]
            elif kind == "prepared":
                state.status = "Training with source-separated train/validation/test windows..."
            elif kind == "complete":
                self._train_result = event
            elif kind == "error":
                state.status = "Training failed: " + event["message"]
            self.changed.emit(self.training_device)

    @Slot()
    def _read_live(self):
        for event in self._live_events.feed(bytes(self.live_process.readAllStandardOutput())):
            device_id = self.live_device
            if device_id is None:
                continue
            state = self.state(device_id)
            if event.get("event") == "ready":
                self.live_ready = True
                state.status = (
                    f"Model ready. Waiting for {WINDOW_SIZE} consecutive complete samples."
                )
                self._request_live()
            elif event.get("event") == "prediction":
                self.inflight = None
                if (
                    state.connected
                    and len(state.rows) == WINDOW_SIZE
                    and event["sequence"] == state.rows[-1].sequence
                ):
                    state.prediction = event
                    state.scores.append((state.rows[-1].uptime_ms, event["score"]))
                    state.status = "Live analysis running."
                else:
                    self._request_live()
            elif event.get("event") == "error":
                state.status = "Live analysis failed: " + event["message"]
            self.changed.emit(device_id)

    @Slot()
    def _train_error_output(self):
        text = bytes(self.train_process.readAllStandardError()).decode("utf-8", "replace")
        if self.training_device:
            state = self.state(self.training_device)
            state.summary = (state.summary + "\n" + text)[-16000:]

    @Slot()
    def _live_error_output(self):
        self.live_process.readAllStandardError()

    @Slot(int, QProcess.ExitStatus)
    def _train_finished(self, code, status):
        self._read_train()
        device_id = self.training_device
        self.training_device = None
        if device_id is None:
            return
        state = self.state(device_id)
        if code == 0 and self._train_result:
            state.folder = Path(self._train_result["folder"])
            state.report = self._train_result["report"]
            state.status = "Training and held-out evaluation completed."
            self._persist_workspace(device_id)
        elif "failed" not in state.status.lower() and "cancel" not in state.status.lower():
            state.status = f"Training process exited with code {code}. See model output."
        self.changed.emit(device_id)

    @Slot(int, QProcess.ExitStatus)
    def _live_finished(self, code, status):
        device_id = self.live_device
        self.live_device, self.live_ready, self.inflight = None, False, None
        if device_id is not None:
            state = self.state(device_id)
            state.prediction = None
            if "failed" not in state.status.lower():
                state.status = f"Live process exited with code {code}."
            self.changed.emit(device_id)

    @Slot(QProcess.ProcessError)
    def _train_start_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._train_finished(-1, QProcess.ExitStatus.CrashExit)

    @Slot(QProcess.ProcessError)
    def _live_start_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._live_finished(-1, QProcess.ExitStatus.CrashExit)

    def shutdown(self):
        if self._closing:
            return
        self._closing = True
        for device_id in list(self.states):
            self.stop_recording(device_id)
        self.stop_live()
        if self.train_process.state() != QProcess.ProcessState.NotRunning:
            self.train_process.kill()
            self.train_process.waitForFinished(1000)
