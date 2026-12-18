"""A guided, visual workflow for real board telemetry experiments."""

import shutil
import time
import weakref
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nodelink.ai.data import MIN_COMPLETE_SAMPLES, WINDOW_SIZE
from nodelink.features._ai_charts import ErrorHistogram, LearningChart, ModelDiagram, ScoreDial
from nodelink.features._ai_widgets import Disclosure, MetricTile, section, tile_row
from nodelink.protocols.board_monitor import TELEMETRY_STALE_SECONDS
from nodelink.ui.feature import FeatureDefinition, RefreshingFeaturePanel
from nodelink.ui.widgets import button_row, fill_table, read_only_table, wrapped_label

CHANNELS = ("Temperature (\u00b0F)", "Supply voltage (V)", "Board RSSI (dBm)")


def duration_text(milliseconds):
    seconds = max(0, int(milliseconds / 1000))
    return f"{seconds // 60}:{seconds % 60:02d}"


class AiLabPanel(RefreshingFeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.device_id, self.store = context.device_id, context.controller.ai
        self._recording_list = self._history = self._report = None
        self._prediction = self._scores = self._summary = self._preview_signature = None
        title = QLabel("AI Lab", self)
        title.setObjectName("featureTitle")
        description = wrapped_label(
            "Learn your board's normal patterns. See what changes.", self, role="muted"
        )
        self.overview = wrapped_label("", self, role="muted")
        self.status = wrapped_label("", self, role="muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.steps = QTabWidget(self)
        self.steps.setObjectName("aiSteps")
        self._build_data()
        self._build_model()
        self._build_training()
        self._build_evaluation()
        self._build_live()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(self.overview)
        layout.addWidget(self.steps, 1)
        layout.addWidget(self.status)
        self.store.changed.connect(self._changed)
        self.refresh()

    def _page(self, title):
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 14, 2, 8)
        layout.setSpacing(14)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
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
            self.store.state(self.device_id).status = str(exc)
            self.refresh()

    def _build_data(self):
        page, layout = self._page("1  Data")
        card, content = section(
            page,
            "Teach it normal",
            "Record ordinary board activity. Five minutes is a useful starting point.",
        )
        self.record_button = self._button("Record data", "_start_recording", card, True)
        self.stop_record_button = self._button("Stop recording", "_stop_recording", card)
        self.next_train_button = self._button("Continue to Train", "_open_training", card)
        content.addLayout(
            button_row(self.record_button, self.stop_record_button, self.next_train_button)
        )
        self.data_summary = wrapped_label("", card)
        content.addWidget(self.data_summary)
        self.capture_progress = QProgressBar(card)
        self.capture_progress.setObjectName("aiProgress")
        self.capture_progress.setRange(0, MIN_COMPLETE_SAMPLES)
        self.capture_progress.setTextVisible(False)
        content.addWidget(self.capture_progress)
        self.sample_count = MetricTile("Complete samples", "150 minimum", card)
        self.capture_time = MetricTile("Recorded time", "Board timestamps", card)
        self.completeness = MetricTile("Complete readings", "All three channels", card)
        content.addLayout(tile_row(self.sample_count, self.capture_time, self.completeness))
        layout.addWidget(card)

        card, content = section(page, "Incoming signal", "Recent measurements from this board.")
        self.preview_channel = QComboBox(card)
        self.preview_channel.addItems(CHANNELS)
        self.preview_channel.currentIndexChanged.connect(self._update_data_preview)
        content.addWidget(self.preview_channel)
        self.data_chart = LearningChart(card)
        content.addWidget(self.data_chart)
        self.sample_status = wrapped_label("Waiting for telemetry", card, role="muted")
        content.addWidget(self.sample_status)
        layout.addWidget(card)
        self.recording_details = Disclosure("Manage recordings", page)
        self.recording_list = QListWidget(self.recording_details.body)
        self.recording_list.setObjectName("aiRecordings")
        self.recording_list.setAccessibleName("Normal telemetry recordings")
        self.recording_list.setMaximumHeight(145)
        self.load_data_button = self._button("Load CSV", "_load_csv", page)
        self.save_data_button = self._button("Export recordings", "_export_recordings", page)
        self.clear_data_button = self._button("Clear selection", "_clear_recordings", page)
        self.recording_details.content.addWidget(self.recording_list)
        self.recording_details.content.addLayout(
            button_row(self.load_data_button, self.save_data_button, self.clear_data_button)
        )
        self.recording_details.content.addWidget(
            wrapped_label(
                "Only real, complete samples enter a window. Missing readings and gaps break the sequence.",
                page,
                role="muted",
            )
        )
        layout.addWidget(self.recording_details)
        layout.addStretch()

    def _build_model(self):
        page, layout = self._page("2  Model")
        card, content = section(
            page,
            "A small autoencoder",
            "Compress a 30-sample window, then reconstruct it. Unfamiliar patterns produce more error.",
        )
        content.addWidget(ModelDiagram(card))
        content.addWidget(
            wrapped_label(
                "New experiments use Sequential / Dense layers, MSE loss, and Adam at 0.001.",
                card,
                role="muted",
            )
        )
        layout.addWidget(card)
        self.model_size = MetricTile("Parameters", "Small desktop model", page)
        self.model_window = MetricTile("Input window", "Consecutive samples", page)
        self.model_channels = MetricTile("Measurements", "Temperature / VDD / RSSI", page)
        self.model_size.set_value("6,434")
        self.model_window.set_value("30 samples")
        self.model_channels.set_value("3 channels")
        layout.addLayout(tile_row(self.model_size, self.model_window, self.model_channels))
        self.load_model_button = self._button("Load saved experiment", "_load_model", page)
        layout.addLayout(button_row(self.load_model_button))
        self.model_details = Disclosure("View Keras model and preprocessing", page)
        self.model_summary = QPlainTextEdit(self.model_details.body)
        self.model_summary.setReadOnly(True)
        self.model_summary.setMinimumHeight(190)
        self.model_summary.setPlainText(
            "Sequential: Input(30, 3) -> Flatten -> Dense(32, relu) -> Dense(8, relu)\n"
            "-> Dense(32, relu) -> Dense(90, linear) -> Reshape(30, 3)\n\n"
            "compile(loss='mse', optimizer=Adam(0.001), metrics=['mae'])\n\n"
            "6,434 parameters. Seed 42. Training-only standardization.\n"
            "Canonical inputs: Celsius, volts, dBm. Signal visuals use Fahrenheit."
        )
        self.model_details.content.addWidget(self.model_summary)
        layout.addWidget(self.model_details)
        layout.addStretch()

    def _build_training(self):
        page, layout = self._page("3  Train")
        card, content = section(
            page,
            "Train your baseline",
            "60% training / 20% validation / 20% test. Source rows are split before windowing.",
        )
        settings = QFormLayout()
        self.epochs = QSpinBox(card)
        self.epochs.setRange(1, 500)
        self.epochs.setValue(50)
        self.batch_size = QSpinBox(card)
        self.batch_size.setRange(1, 256)
        self.batch_size.setValue(32)
        settings.addRow("Epochs", self.epochs)
        settings.addRow("Batch size", self.batch_size)
        content.addLayout(settings)
        self.train_button = self._button("Train model", "_train", card, True)
        self.cancel_button = self._button("Cancel training", "_cancel_training", card)
        content.addLayout(button_row(self.train_button, self.cancel_button))
        self.train_readiness = wrapped_label("", card, role="muted")
        content.addWidget(self.train_readiness)
        self.training_progress = QProgressBar(card)
        self.training_progress.setObjectName("aiProgress")
        self.training_progress.setRange(0, 50)
        self.training_progress.setValue(0)
        self.training_progress.setTextVisible(False)
        content.addWidget(self.training_progress)
        layout.addWidget(card)
        card, content = section(
            page, "Learning curves", "Lower error is better. Compare training with validation."
        )
        self.loss_chart = LearningChart(card)
        content.addWidget(self.loss_chart)
        layout.addWidget(card)
        layout.addStretch()

    def _build_evaluation(self):
        page, layout = self._page("4  Evaluate")
        card, content = section(page, "How well does it recognize normal?")
        self.evaluation_heading = wrapped_label("Train or load a model to see its results.", card)
        self.evaluation_heading.setObjectName("aiHeadline")
        self.evaluation_note = wrapped_label(
            "Evaluation uses held-out normal recordings.", card, role="muted"
        )
        content.addWidget(self.evaluation_heading)
        content.addWidget(self.evaluation_note)
        self.flag_rate = MetricTile("Normal windows flagged", "False alarms on held-out data", card)
        self.test_windows = MetricTile("Test windows", "Unseen during training", card)
        self.test_error = MetricTile("Test error (MSE)", "Reconstruction error", card)
        content.addLayout(tile_row(self.flag_rate, self.test_windows, self.test_error))
        layout.addWidget(card)
        card, content = section(
            page, "Held-out errors", "The dashed line is the learned threshold."
        )
        self.error_histogram = ErrorHistogram(card)
        content.addWidget(self.error_histogram)
        layout.addWidget(card)
        self.evaluation_details = Disclosure("Full evaluation details", page)
        self.results = read_only_table(
            ("Measure", "Held-out results"), self.evaluation_details.body, stretch_all=True
        )
        self.results.setMinimumHeight(270)
        self.evaluation_details.content.addWidget(self.results)
        layout.addWidget(self.evaluation_details)
        self.export_model_button = self._button("Export experiment", "_export_model", page)
        self.go_live_button = self._button("Continue to Live", "_open_live", page, True)
        layout.addLayout(button_row(self.go_live_button, self.export_model_button))
        layout.addWidget(
            wrapped_label(
                "Normal-only evaluation measures false alarms. Labeled abnormal examples are needed to measure detection accuracy.",
                page,
                role="muted",
            )
        )
        layout.addStretch()

    def _build_live(self):
        page, layout = self._page("5  Live")
        card, content = section(page, "Pattern monitor")
        self.start_live_button = self._button("Start analysis", "_start_live", card, True)
        self.stop_live_button = self._button("Stop analysis", "_stop_live", card)
        heading = content.takeAt(0).widget()
        actions = QHBoxLayout()
        actions.addWidget(heading, 1)
        actions.addWidget(self.start_live_button)
        actions.addWidget(self.stop_live_button)
        content.addLayout(actions)
        content.setSpacing(8)
        row = QHBoxLayout()
        self.score_dial = ScoreDial(card)
        row.addWidget(self.score_dial)
        text = QVBoxLayout()
        self.live_label = wrapped_label("Train or load a model first.", card)
        self.live_label.setObjectName("aiHeadline")
        self.score_label = wrapped_label("", card, role="muted")
        self.model_quality = wrapped_label("", card, role="muted")
        text.addWidget(self.live_label)
        text.addWidget(self.score_label)
        text.addWidget(self.model_quality)
        row.addLayout(text, 1)
        content.addLayout(row)
        self.score_bar = QProgressBar(card)
        self.score_bar.setObjectName("aiProgress")
        self.score_bar.setRange(0, 200)
        self.score_bar.setValue(0)
        self.score_bar.setTextVisible(False)
        self.score_bar.hide()
        content.addWidget(
            wrapped_label(
                "1.0x is the learned boundary. A higher score means less familiar, not a diagnosed fault.",
                card,
                role="muted",
            )
        )
        layout.addWidget(card)
        self.live_temperature = MetricTile("Chip temperature", "Live board reading", page)
        self.live_voltage = MetricTile("Supply voltage", "MCU VDD", page)
        self.live_rssi = MetricTile("Board RSSI", "Received signal strength", page)
        self.channel = QComboBox(page)
        self.channel.addItems(CHANNELS)
        self.channel.currentIndexChanged.connect(self._update_prediction_chart)
        layout.addWidget(self.channel)
        prediction_card, content = section(page, "Measured vs reconstructed")
        self.prediction_chart = LearningChart(prediction_card)
        content.addWidget(self.prediction_chart)
        score_card, content = section(page, "Recent anomaly scores")
        self.score_chart = LearningChart(score_card)
        content.addWidget(self.score_chart)
        self.live_charts = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.live_charts.addWidget(prediction_card, 1)
        self.live_charts.addWidget(score_card, 1)
        layout.addLayout(self.live_charts)
        layout.addLayout(tile_row(self.live_temperature, self.live_voltage, self.live_rssi))
        layout.addWidget(
            wrapped_label(
                "Missing or stale telemetry pauses scoring. Score / threshold is not a probability.",
                page,
                role="muted",
            )
        )
        layout.addStretch()

    @Slot(str)
    def _changed(self, device_id):
        if device_id == self.device_id:
            self.refresh()

    def on_session(self, info):
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "live_charts"):
            self.live_charts.setDirection(
                QBoxLayout.Direction.TopToBottom
                if self.width() < 700
                else QBoxLayout.Direction.LeftToRight
            )

    def refresh(self):
        state = self.store.state(self.device_id)
        training = self.store.training_device is not None
        own_training = self.store.training_device == self.device_id
        complete = sum(r["complete"] for r in state.recordings)
        fresh = (
            state.connected
            and state.last_received is not None
            and time.monotonic() - state.last_received <= TELEMETRY_STALE_SECONDS
        )
        board = (
            "Board live"
            if fresh
            else "Waiting for telemetry"
            if state.connected
            else "Board offline"
        )
        model = "Model ready" if state.folder else "No trained model"
        self.overview.setText(f"{board}  |  {len(state.recordings)} saved recording(s)  |  {model}")
        self.status.setText(state.status)
        self._refresh_recordings(state, complete, own_training)
        self._refresh_training(state, complete, training, own_training)
        self._refresh_live(state, training)
        self._update_data_preview()

    def _refresh_recordings(self, state, complete, own_training):
        active = state.recording
        self.record_button.setEnabled(state.connected and active is None and not own_training)
        self.record_button.setToolTip(
            "" if state.connected else "Connect the board to record real telemetry."
        )
        self.stop_record_button.setEnabled(active is not None)
        self.load_data_button.setEnabled(not own_training)
        self.clear_data_button.setEnabled(
            bool(state.recordings) and active is None and not own_training
        )
        self.save_data_button.setEnabled(bool(state.recordings))
        self.next_train_button.setEnabled(
            complete >= MIN_COMPLETE_SAMPLES and active is None and not own_training
        )
        total = sum(r["count"] for r in state.recordings)
        duration = sum(r.get("duration_ms", 0) for r in state.recordings)
        captured = active["complete"] if active else 0
        if active:
            total += active["count"]
            duration += max(
                0, (active.get("last_uptime_ms") or 0) - (active.get("first_uptime_ms") or 0)
            )
        available = complete + captured
        self.sample_count.set_value(f"{available:,}", f"{MIN_COMPLETE_SAMPLES} minimum to train")
        self.capture_time.set_value(duration_text(duration))
        self.completeness.set_value(
            f"{available / total:.0%}" if total else "--",
            f"{total - available:,} incomplete readings",
        )
        self.capture_progress.setValue(min(MIN_COMPLETE_SAMPLES, available))
        if active:
            message = f"Recording: {active['count']:,} samples collected. Stop when you have a useful normal session."
        elif available >= MIN_COMPLETE_SAMPLES:
            message = f"{available:,} complete samples ready. Continue to Train, or collect another normal session."
        else:
            message = f"Record at least {MIN_COMPLETE_SAMPLES} complete samples. Longer, varied recordings give a better baseline."
        self.data_summary.setText(message)
        paths = [(r["path"], r["count"], r["complete"]) for r in state.recordings]
        if paths != self._recording_list:
            self._recording_list = paths
            self.recording_list.clear()
            for path, total, valid in paths:
                self.recording_list.addItem(f"{Path(path).name}  |  {valid:,}/{total:,} complete")
            self.recording_details.toggle.setText(f"Manage recordings ({len(paths)})")

    def _refresh_training(self, state, complete, training, own_training):
        reason = self.store.dependency_problem()
        if not reason and complete < MIN_COMPLETE_SAMPLES:
            reason = f"Need at least {MIN_COMPLETE_SAMPLES} complete normal samples; currently {complete}."
        if state.recording is not None:
            reason = "Stop recording before training."
        elif training:
            reason = "Training in progress. Board controls remain available."
        self.train_readiness.setText(
            reason or "Ready to train. Your last saved model stays available."
        )
        self.train_button.setEnabled(not reason)
        self.train_button.setToolTip(reason)
        self.cancel_button.setEnabled(own_training)
        self.epochs.setEnabled(not own_training)
        self.batch_size.setEnabled(not own_training)
        self.load_model_button.setEnabled(not training)
        self.export_model_button.setEnabled(state.folder is not None and not own_training)
        self.go_live_button.setEnabled(state.folder is not None and not training)
        if state.summary and state.summary != self._summary:
            self._summary = state.summary
            self.model_summary.setPlainText(state.summary)
        history = tuple(tuple(state.history.get(key, [])) for key in ("loss", "val_loss"))
        if history != self._history:
            self._history = history
            self.loss_chart.set_series(
                [
                    ("Training", "#2aaca4", list(enumerate(history[0], 1))),
                    ("Validation", "#df9644", list(enumerate(history[1], 1))),
                ],
                "Reconstruction error by epoch",
            )
        if own_training and not history[0]:
            self.training_progress.setRange(0, 0)
        else:
            total = (
                self.epochs.value()
                if own_training
                else max(1, len(history[0]) or self.epochs.value())
            )
            self.training_progress.setRange(0, total)
            self.training_progress.setValue(len(history[0]))
        if state.report is not self._report:
            self._report = state.report
            self._update_results()

    def _refresh_live(self, state, training):
        live = self.store.live_device == self.device_id
        self.start_live_button.setEnabled(
            state.folder is not None and state.connected and not training and not live
        )
        self.start_live_button.setToolTip(
            "Train/load a model and connect this board."
            if not self.start_live_button.isEnabled()
            else ""
        )
        self.stop_live_button.setEnabled(live)
        stale = (
            state.last_received is None
            or time.monotonic() - state.last_received > TELEMETRY_STALE_SECONDS
        )
        prediction, report = state.prediction, state.report
        valid = (
            live
            and state.connected
            and not stale
            and prediction is not None
            and len(state.rows) == WINDOW_SIZE
        )
        if not live:
            text = "Train or load a model first." if state.folder is None else "Ready to analyze"
        elif not state.connected:
            text = "Board offline"
        elif stale:
            text = "Waiting for fresh telemetry"
        elif not valid:
            text = f"Building a window: {len(state.rows)}/{WINDOW_SIZE}"
        else:
            text = (
                "Unusual pattern"
                if prediction["score"] > report["threshold"]
                else "Familiar pattern"
            )
        self.live_label.setText(text)
        self.model_quality.setText(
            "Early baseline: collect more normal activity."
            if report and report["preliminary"]
            else "High normal flag rate: broaden the training data."
            if report and report["test_flagged_fraction"] > 0.1
            else ""
        )
        if valid:
            ratio = prediction["score"] / report["threshold"]
            self.score_dial.set_ratio(ratio)
            self.score_bar.setValue(min(200, round(ratio * 100)))
            errors = prediction["channel_errors"]
            channel = ("temperature", "voltage", "RSSI")[max(range(3), key=lambda i: errors[i])]
            self.score_label.setText(
                f"Score {prediction['score']:.4g}  /  Threshold {report['threshold']:.4g}\n"
                f"Largest contribution: {channel}"
            )
        else:
            self.score_dial.set_ratio(None)
            self.score_bar.setValue(0)
            self.score_label.setText(
                "Scoring starts with 30 consecutive, complete readings."
                if live
                else "Start analysis to compare live data with your saved baseline."
            )
        values = state.rows[-1].values if state.rows else (None, None, None)
        hint = "Live" if state.connected and not stale else "No fresh reading"
        self.live_temperature.set_value(
            "--" if values[0] is None else f"{values[0] * 9 / 5 + 32:.1f} \u00b0F", hint
        )
        self.live_voltage.set_value("--" if values[1] is None else f"{values[1]:.3f} V", hint)
        self.live_rssi.set_value("--" if values[2] is None else f"{values[2]:.0f} dBm", hint)
        scores = tuple(state.scores)
        if scores != self._scores:
            self._scores = scores
            points = [(t / 1000, value) for t, value in scores]
            series = [("Score", "#2aaca4", points)]
            if report and points:
                series.append(
                    (
                        "Threshold",
                        "#df9644",
                        [(points[0][0], report["threshold"]), (points[-1][0], report["threshold"])],
                    )
                )
            self.score_chart.set_series(series, "By board time (seconds)")
        if prediction is not self._prediction:
            self._prediction = prediction
            self._update_prediction_chart()

    def _update_results(self):
        report = self._report
        if not report:
            self.results.setRowCount(0)
            return
        self.flag_rate.set_value(f"{report['test_flagged_fraction']:.1%}")
        self.test_windows.set_value(f"{report['window_counts'][2]:,}")
        self.test_error.set_value(f"{report['test_mse']:.4g}")
        self.model_size.set_value(f"{report['parameters']:,}")
        self.error_histogram.set_errors(report.get("test_errors", []), report["threshold"])
        self.evaluation_heading.setText(
            "An early baseline"
            if report["preliminary"]
            else "Needs more normal variety"
            if report["test_flagged_fraction"] > 0.1
            else "Ready for live trials"
        )
        self.evaluation_note.setText(
            f"{report['test_flagged_fraction']:.1%} of held-out normal windows were flagged. "
            + (
                "Validation/test sessions are still short."
                if report["preliminary"]
                else "Compare live results across ordinary conditions before relying on the baseline."
            )
        )
        pairs = [
            (
                "Training / validation / test windows",
                " / ".join(str(v) for v in report["window_counts"]),
            ),
            ("Held-out reconstruction MSE", f"{report['test_mse']:.6g}"),
            ("Held-out reconstruction MAE", f"{report['test_mae']:.6g}"),
            ("Normal test windows flagged", f"{report['test_flagged_fraction']:.1%}"),
            (
                "Simple z-score baseline: normal windows flagged",
                f"{report['baseline_flagged_fraction']:.1%}",
            ),
            ("Validation anomaly threshold (MSE)", f"{report['threshold']:.6g}"),
            ("Training time", f"{report['training_seconds']:.2f} seconds"),
            ("Trainable parameters", f"{report['parameters']:,}"),
        ]
        fill_table(self.results, pairs)
        self._update_prediction_chart()

    def _update_data_preview(self, *_):
        state = self.store.state(self.device_id)
        channel = self.preview_channel.currentIndex()
        rows = tuple(state.rows)
        signature = (channel, tuple((row.sequence, row.uptime_ms) for row in rows))
        if signature != self._preview_signature:
            self._preview_signature = signature
            points = [
                (
                    row.uptime_ms / 1000,
                    row.values[channel] * 9 / 5 + 32 if channel == 0 else row.values[channel],
                )
                for row in rows
            ]
            self.data_chart.set_series(
                [("Measured", "#2aaca4", points)] if points else [],
                self.preview_channel.currentText(),
            )
        age = (
            None if state.last_received is None else max(0, time.monotonic() - state.last_received)
        )
        self.sample_status.setText(
            "No device readings yet."
            if age is None
            else f"Last received {age:.1f}s ago  |  Board time on the x-axis (seconds)"
        )

    def _update_prediction_chart(self, *_):
        state = self.store.state(self.device_id)
        prediction = state.prediction
        if prediction is None and state.report:
            prediction = {
                "actual": state.report["example_actual"],
                "reconstructed": state.report["example_reconstructed"],
            }
        if prediction is None:
            self.prediction_chart.set_series([], "Actual versus reconstructed")
            return
        channel = self.channel.currentIndex()
        series = []
        for key, label, color in (
            ("actual", "Measured", "#2aaca4"),
            ("reconstructed", "Model", "#df9644"),
        ):
            values = [row[channel] for row in prediction[key]]
            if channel == 0:
                values = [value * 9 / 5 + 32 for value in values]
            series.append((label, color, list(enumerate(values))))
        source = "Last scored window" if state.prediction is not None else "Saved test example"
        self.prediction_chart.set_series(series, f"{source}: {self.channel.currentText()}")

    def _open_training(self):
        self.steps.setCurrentIndex(2)

    def _open_live(self):
        self.steps.setCurrentIndex(4)

    def _start_recording(self):
        self.store.start_recording(self.device_id)

    def _stop_recording(self):
        self.store.stop_recording(self.device_id)

    def _clear_recordings(self):
        self.store.clear_recordings(self.device_id)

    def _train(self):
        self.store.start_training(
            self.device_id, epochs=self.epochs.value(), batch_size=self.batch_size.value()
        )

    def _cancel_training(self):
        self.store.cancel_training()

    def _start_live(self):
        self.store.start_live(self.device_id)

    def _stop_live(self):
        self.store.stop_live()

    def _load_csv(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Load normal telemetry recordings",
            str(self.store.root / "recordings"),
            "CSV recordings (*.csv)",
        )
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
        folder = QFileDialog.getExistingDirectory(
            self, "Load experiment folder", str(self.store.root / "models")
        )
        if folder:
            self.store.load_experiment(self.device_id, folder)

    def _export_model(self):
        folder = QFileDialog.getExistingDirectory(self, "Export experiment into folder")
        if folder:
            destination = self.store.export_experiment(self.device_id, folder)
            self.store.state(self.device_id).status = "Exported experiment to " + str(destination)
            self.refresh()


FEATURE = FeatureDefinition(
    "ai_lab",
    "AI Lab",
    AiLabPanel,
    required_capabilities=frozenset({"board.monitor"}),
    order=18,
    available_offline=True,
)
