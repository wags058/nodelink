"""A course-style workflow: data, Sequential model, fit, evaluate, and live inference."""

import shutil
import time
import weakref
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from nodelink.ai.data import MIN_COMPLETE_SAMPLES, WINDOW_SIZE
from nodelink.protocols.board_monitor import TELEMETRY_STALE_SECONDS
from nodelink.features._ai_charts import LearningChart
from nodelink.ui.feature import FeatureDefinition, RefreshingFeaturePanel
from nodelink.ui.widgets import button_row, fill_table, read_only_table, wrapped_label


class AiLabPanel(RefreshingFeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.device_id, self.store = context.device_id, context.controller.ai
        self._recording_list = None
        self._history = None
        self._report = None
        self._prediction = None
        self._scores = None
        self._summary = None
        title = QLabel("AI Lab", self)
        title.setObjectName("featureTitle")
        description = wrapped_label(
            "Record normal board behavior, train a Keras autoencoder, and analyze live data on this computer.", self, role='muted',
        )
        self.status = wrapped_label("", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.steps = QTabWidget(self)
        self._build_data()
        self._build_model()
        self._build_training()
        self._build_evaluation()
        self._build_live()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(self.steps, 1)
        layout.addWidget(self.status)
        self.store.changed.connect(self._changed)
        self.refresh()

    def _page(self, title):
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.steps.addTab(scroll, title)
        return content, layout

    def _button(self, text, action, parent, primary=False):
        button = QPushButton(text, parent)
        if primary:
            button.setObjectName("primary")
        owner = weakref.ref(self)
        def invoke():
            panel = owner()
            if panel is not None:
                panel._act(getattr(panel, action))
        button.clicked.connect(invoke)
        return button

    def _act(self, action):
        try:
            action()
        except (ValueError, OSError, KeyError) as exc:
            state = self.store.state(self.device_id)
            state.status = str(exc)
            self.refresh()

    def _build_data(self):
        page, layout = self._page("1  Data")
        layout.addWidget(wrapped_label(
            "Like your CSCI 541 datasets: collect normal examples first. Keep ordinary warm-up and "
            "radio variation in the recordings. At least 150 complete samples are needed; "
            "five minutes or more gives a more useful first experiment.", page, role="muted"))
        self.record_button = self._button("Record normal behavior",
            "_start_recording", page, True)
        self.stop_record_button = self._button("Stop recording",
            "_stop_recording", page)
        layout.addLayout(button_row(self.record_button, self.stop_record_button))
        self.data_summary = wrapped_label("", page)
        layout.addWidget(self.data_summary)
        self.recording_list = QListWidget(page)
        self.recording_list.setAccessibleName("Normal telemetry recordings")
        layout.addWidget(self.recording_list, 1)
        self.load_data_button = self._button("Load CSV", "_load_csv", page)
        self.save_data_button = self._button("Export recordings", "_export_recordings", page)
        self.clear_data_button = self._button("Clear selection",
            "_clear_recordings", page)
        layout.addLayout(button_row(self.load_data_button, self.save_data_button, self.clear_data_button))
        layout.addWidget(wrapped_label(
            "Source rows are split 60% training / 20% validation / 20% test before making 30-sample "
            "windows. Standardization uses training data only. Gaps and missing values break a "
            "window; measurements are never invented.", page, role="muted"))

    def _build_model(self):
        page, layout = self._page("2  Model")
        layout.addWidget(wrapped_label(
            "The same Sequential / Dense / compile / summary structure as your class notebooks. "
            "The model reconstructs its input instead of predicting a class label.", page, role="muted"))
        self.model_summary = QPlainTextEdit(page)
        self.model_summary.setReadOnly(True)
        self.model_summary.setMinimumHeight(190)
        self.model_summary.setPlainText(
            "Input: 30 samples x 3 measurements\n"
            "Flatten: 90 values\n"
            "Dense(32, activation='relu', kernel_initializer='he_normal')\n"
            "Dense(8, activation='relu')  # compressed representation\n"
            "Dense(32, activation='relu')\n"
            "Dense(90, activation='linear')\n"
            "Reshape((30, 3))\n\n"
            "model.compile(loss='mse', optimizer=Adam(0.001), metrics=['mae'])\n"
            "model.summary()\n\n6,434 trainable parameters; random seed 42.")
        layout.addWidget(self.model_summary, 1)
        self.load_model_button = self._button("Load saved experiment", "_load_model", page)
        layout.addWidget(self.load_model_button)
        layout.addWidget(wrapped_label(
            "Model input units stay Celsius, volts, and dBm, then are standardized independently. "
            "Temperature visuals use Fahrenheit. Near-constant channels have a scaling floor "
            "so tiny ADC changes do not overwhelm the other measurements.", page, role="muted"))

    def _build_training(self):
        page, layout = self._page("3  Train")
        settings = QFormLayout()
        self.epochs = QSpinBox(page)
        self.epochs.setRange(1, 500)
        self.epochs.setValue(50)
        self.batch_size = QSpinBox(page)
        self.batch_size.setRange(1, 256)
        self.batch_size.setValue(32)
        settings.addRow("Epochs", self.epochs)
        settings.addRow("Batch size", self.batch_size)
        settings.addRow("Optimizer / learning rate", QLabel("Adam / 0.001", page))
        layout.addLayout(settings)
        self.train_button = self._button("Train and evaluate",
            "_train", page, True)
        self.cancel_button = self._button("Cancel training", "_cancel_training", page)
        layout.addLayout(button_row(self.train_button, self.cancel_button))
        self.train_readiness = wrapped_label("", page)
        layout.addWidget(self.train_readiness)
        self.loss_chart = LearningChart(page)
        layout.addWidget(self.loss_chart, 1)
        layout.addWidget(wrapped_label(
            "history = model.fit(x_train, x_train, validation_data=(x_validation, x_validation), ...)\n"
            "Training runs in a separate process. Evaluation uses the final epoch; the test split "
            "does not select model weights or the anomaly threshold.", page, role="muted"))

    def _build_evaluation(self):
        page, layout = self._page("4  Evaluate")
        self.results = read_only_table(("Measure", "Held-out results"), page, stretch_all=True)
        self.results.setMinimumHeight(200)
        layout.addWidget(self.results, 1)
        self.evaluation_note = wrapped_label("Train or load an experiment to evaluate it.", page)
        layout.addWidget(self.evaluation_note)
        self.export_model_button = self._button("Export experiment", "_export_model", page)
        layout.addWidget(self.export_model_button)
        layout.addWidget(wrapped_label(
            "The threshold is the 99th percentile of validation reconstruction errors. "
            "Normal test windows above it are false alarms. Without labeled abnormal examples, "
            "these results do not measure anomaly-detection accuracy.", page, role="muted"))

    def _build_live(self):
        page, layout = self._page("5  Live")
        self.start_live_button = self._button("Start live analysis",
            "_start_live", page, True)
        self.stop_live_button = self._button("Stop analysis", "_stop_live", page)
        layout.addLayout(button_row(self.start_live_button, self.stop_live_button))
        self.live_label = QLabel("Train or load a model first.", page)
        self.live_label.setStyleSheet("font-size: 15pt; font-weight: 600;")
        self.live_label.setWordWrap(True)
        layout.addWidget(self.live_label)
        self.score_bar = QProgressBar(page)
        self.score_bar.setRange(0, 200)
        self.score_bar.setValue(0)
        self.score_bar.setFormat("No score")
        layout.addWidget(self.score_bar)
        self.score_label = wrapped_label("", page)
        layout.addWidget(self.score_label)
        self.model_quality = wrapped_label("", page)
        layout.addWidget(self.model_quality)
        self.score_chart = LearningChart(page)
        self.channel = QComboBox(page)
        self.channel.addItems(("Temperature (F)", "Supply voltage (V)", "Board RSSI (dBm)"))
        self.channel.currentIndexChanged.connect(self._update_prediction_chart)
        layout.addWidget(self.channel)
        self.prediction_chart = LearningChart(page)
        charts = QHBoxLayout()
        charts.addWidget(self.score_chart, 1)
        charts.addWidget(self.prediction_chart, 1)
        layout.addLayout(charts)
        layout.addWidget(wrapped_label(
            "An unusual pattern means unfamiliar compared with training data. It does not identify "
            "a hardware fault. Score/threshold is not a probability. Missing or stale telemetry "
            "pauses analysis rather than being classified as normal.", page, role="muted"))

    @Slot(str)
    def _changed(self, device_id):
        if device_id == self.device_id:
            self.refresh()

    def on_session(self, info):
        self.refresh()

    def refresh(self):
        state = self.store.state(self.device_id)
        training = self.store.training_device is not None
        own_training = self.store.training_device == self.device_id
        complete = sum(recording["complete"] for recording in state.recordings)
        self.status.setText(state.status)
        self._refresh_recordings(state, complete, own_training)
        self._refresh_training(state, complete, training, own_training)
        self._refresh_live(state, training)

    def _refresh_recordings(self, state, complete, own_training):
        active_recording = state.recording is not None
        self.record_button.setEnabled(state.connected and not active_recording and not own_training)
        self.record_button.setToolTip("" if state.connected else "Connect the board to record real telemetry.")
        self.stop_record_button.setEnabled(active_recording)
        self.load_data_button.setEnabled(not own_training)
        self.clear_data_button.setEnabled(bool(state.recordings) and not active_recording and not own_training)
        self.save_data_button.setEnabled(bool(state.recordings))
        count = state.recording["count"] if active_recording else 0
        suffix = f" Recording now: {count} samples." if active_recording else ""
        self.data_summary.setText(f"{len(state.recordings)} selected recording(s), {complete} complete samples.{suffix}")
        paths = [(r["path"], r["count"], r["complete"]) for r in state.recordings]
        if paths != self._recording_list:
            self._recording_list = paths
            self.recording_list.clear()
            for path, total, valid in paths:
                self.recording_list.addItem(f"{Path(path).name} - {valid}/{total} complete samples")
    def _refresh_training(self, state, complete, training, own_training):
        reason = self.store.dependency_problem()
        if not reason and complete < MIN_COMPLETE_SAMPLES:
            reason = f"Need at least {MIN_COMPLETE_SAMPLES} complete normal samples; currently {complete}."
        if state.recording is not None:
            reason = "Stop recording before training."
        elif training:
            reason = "An experiment is training. The board controls remain available."
        self.train_readiness.setText(reason or "Ready: 60/20/20 source split, 30-sample windows, seed 42.")
        self.train_button.setEnabled(not reason)
        self.train_button.setToolTip(reason)
        self.cancel_button.setEnabled(own_training)
        self.epochs.setEnabled(not own_training)
        self.batch_size.setEnabled(not own_training)
        self.load_model_button.setEnabled(not training)
        self.export_model_button.setEnabled(state.folder is not None and not own_training)
        if state.summary and state.summary != self._summary:
            self._summary = state.summary
            self.model_summary.setPlainText(state.summary)
        history = tuple(tuple(state.history.get(key, [])) for key in ("loss", "val_loss"))
        if history != self._history:
            self._history = history
            self.loss_chart.set_series([
                ("Training (teal)", "#36c7af", list(enumerate(history[0], 1))),
                ("Validation (orange)", "#f5a65b", list(enumerate(history[1], 1))),
            ], "Reconstruction MSE by epoch")
        if state.report is not self._report:
            self._report = state.report
            self._update_results()
    def _refresh_live(self, state, training):
        live = self.store.live_device == self.device_id
        self.start_live_button.setEnabled(state.folder is not None and state.connected and not training and not live)
        self.start_live_button.setToolTip("Train/load an experiment and connect this board." if not self.start_live_button.isEnabled() else "")
        self.stop_live_button.setEnabled(live)
        stale = state.last_received is None or time.monotonic() - state.last_received > TELEMETRY_STALE_SECONDS
        prediction = state.prediction
        if not live:
            text = "Train or load a model first." if state.folder is None else "Live analysis stopped."
        elif not state.connected:
            text = "Board disconnected - analysis paused."
        elif stale:
            text = "Telemetry unavailable or stale - analysis paused."
        elif prediction is None or len(state.rows) < WINDOW_SIZE:
            text = f"Collecting a complete window: {len(state.rows)}/{WINDOW_SIZE} samples."
        else:
            text = "Unusual pattern" if prediction["score"] > state.report["threshold"] else "Familiar pattern"
        self.live_label.setText(text)
        report = state.report
        self.model_quality.setText(
            f"Preliminary normal-only model: {report['window_counts'][2]} test windows, "
            f"{report['test_flagged_fraction']:.0%} flagged as unusual. "
            "Collect more varied normal recordings if false alarms are high."
            if report and (report["preliminary"] or report["test_flagged_fraction"] > .1) else "")
        valid = live and state.connected and not stale and prediction is not None and len(state.rows) == WINDOW_SIZE
        if valid:
            threshold, score = state.report["threshold"], prediction["score"]
            ratio = score / threshold * 100
            self.score_bar.setValue(min(200, round(ratio)))
            self.score_bar.setFormat(f"{ratio:.0f}% of threshold")
            errors = prediction["channel_errors"]
            channel = ("temperature", "voltage", "RSSI")[max(range(3), key=lambda i: errors[i])]
            self.score_label.setText(f"Reconstruction MSE {score:.6g} | Threshold {threshold:.6g} | "
                                     f"Largest error contribution: {channel}")
        else:
            self.score_bar.setValue(0)
            self.score_bar.setFormat("No current score")
            self.score_label.setText("")
        scores = tuple(state.scores)
        if scores != self._scores:
            self._scores = scores
            points = [(t / 1000, value) for t, value in scores]
            series = [("Score (teal)", "#36c7af", points)]
            if state.report and points:
                series.append(("Threshold (orange)", "#f5a65b",
                    [(points[0][0], state.report["threshold"]), (points[-1][0], state.report["threshold"])]))
            self.score_chart.set_series(series, "Score / threshold by board time (s)")
        if prediction is not self._prediction:
            self._prediction = prediction
            self._update_prediction_chart()

    def _update_results(self):
        report = self._report
        if not report:
            self.results.setRowCount(0)
            return
        pairs = [
            ("Training / validation / test windows", " / ".join(str(v) for v in report["window_counts"])),
            ("Held-out reconstruction MSE", f"{report['test_mse']:.6g}"),
            ("Held-out reconstruction MAE", f"{report['test_mae']:.6g}"),
            ("Normal test windows flagged", f"{report['test_flagged_fraction']:.1%}"),
            ("Simple z-score baseline: normal windows flagged", f"{report['baseline_flagged_fraction']:.1%}"),
            ("Validation anomaly threshold (MSE)", f"{report['threshold']:.6g}"),
            ("Training time", f"{report['training_seconds']:.2f} seconds"),
            ("Trainable parameters", f"{report['parameters']:,}"),
        ]
        fill_table(self.results, pairs)
        self.evaluation_note.setText(
            "Preliminary experiment: fewer than 20 validation/test windows. Record longer, varied "
            "normal sessions before relying on the score."
            if report["preliminary"] else
            "Normal-only held-out evaluation. Record labeled abnormal examples to assess detection performance.")

    def _update_prediction_chart(self, *_):
        state = self.store.state(self.device_id)
        prediction = state.prediction
        if prediction is None and state.report:
            prediction = {"actual": state.report["example_actual"],
                          "reconstructed": state.report["example_reconstructed"]}
        if prediction is None:
            self.prediction_chart.set_series([], "Actual versus reconstructed")
            return
        channel = self.channel.currentIndex()
        series = []
        for key, label, color in (("actual", "Actual (teal)", "#36c7af"),
                                   ("reconstructed", "Model (orange)", "#f5a65b")):
            values = [row[channel] for row in prediction[key]]
            if channel == 0:
                values = [value * 9 / 5 + 32 for value in values]
            series.append((label, color, list(enumerate(values))))
        self.prediction_chart.set_series(series, self.channel.currentText())

    def _start_recording(self):
        self.store.start_recording(self.device_id)

    def _stop_recording(self):
        self.store.stop_recording(self.device_id)

    def _clear_recordings(self):
        self.store.clear_recordings(self.device_id)

    def _train(self):
        self.store.start_training(self.device_id, epochs=self.epochs.value(),
                                  batch_size=self.batch_size.value())

    def _cancel_training(self):
        self.store.cancel_training()

    def _start_live(self):
        self.store.start_live(self.device_id)

    def _stop_live(self):
        self.store.stop_live()

    def _load_csv(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Load normal telemetry recordings",
            str(self.store.root / "recordings"), "CSV recordings (*.csv)")
        if paths:
            self.store.import_recordings(self.device_id, paths)

    def _export_recordings(self):
        folder = QFileDialog.getExistingDirectory(self, "Export selected recordings")
        if folder:
            for recording in self.store.state(self.device_id).recordings:
                source = Path(recording["path"])
                target = Path(folder) / source.name
                if target.exists():
                    target = target.with_stem(target.stem + "-" + uuid4().hex[:6])
                shutil.copyfile(source, target)
            self.store.state(self.device_id).status = "Selected CSV recordings exported."
            self.refresh()

    def _load_model(self):
        folder = QFileDialog.getExistingDirectory(self, "Load experiment folder",
                                                  str(self.store.root / "models"))
        if folder:
            self.store.load_experiment(self.device_id, folder)

    def _export_model(self):
        folder = QFileDialog.getExistingDirectory(self, "Export experiment into folder")
        if folder:
            destination = self.store.export_experiment(self.device_id, folder)
            self.store.state(self.device_id).status = "Exported experiment to " + str(destination)
            self.refresh()


FEATURE = FeatureDefinition(
    "ai_lab", "AI Lab", AiLabPanel,
    required_capabilities=frozenset({"board.monitor"}), order=18, available_offline=True,
)
