"""One board's automated verification controls and retained results."""

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QAbstractItemView, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from nodelink.core.contracts import SessionStatus
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.verification.results import SuiteOptions, export_report_csv
from nodelink.verification.runner import REQUIRED_CAPABILITIES


class AutomatedTestsPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.device_id = context.device_id
        self.controller = context.controller
        self.store = self.controller.verifications
        self._connected = False
        self._capable = False
        self._settings_ready = False
        self._timing_ready = False
        self._displayed_run = None
        content = QWidget(self)
        title = QLabel("Automated tests", content)
        title.setObjectName("featureTitle")
        description = QLabel(
            "Verify playback, LED sequences, and timing on the selected board.", content,
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        card = QFrame(content)
        card.setObjectName("card")
        self.configuration_card = card
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        self.tolerance = QDoubleSpinBox(card)
        self.tolerance.setRange(0, 1000)
        self.tolerance.setDecimals(1)
        self.tolerance.setValue(20)
        self.tolerance.setSuffix(" ms")
        self.tolerance.setMaximumWidth(150)
        self.tolerance.setAccessibleName("Allowed step timing error")
        self.tolerance.setToolTip("Maximum absolute error for every measured board step interval.")
        tolerance_row = QHBoxLayout()
        tolerance_row.addWidget(QLabel("Timing tolerance (+/-)", card))
        tolerance_row.addWidget(self.tolerance)
        tolerance_row.addStretch()
        coverage = QLabel("Chase and pairs | 100, 500, 1,000 ms | 8 reports per check", card)
        coverage.setObjectName("muted")
        coverage.setWordWrap(True)
        note = QLabel(
            "The board will cycle through patterns and speeds. Leave its buttons alone. "
            "Original settings are restored when connected; LED phase is not restored.", card,
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        card_layout.addLayout(tolerance_row)
        card_layout.addWidget(coverage)
        card_layout.addWidget(note)
        self.run_button = QPushButton("Run suite", content)
        self.run_button.setObjectName("primary")
        self.cancel_button = QPushButton("Cancel", content)
        self.export_button = QPushButton("Export CSV", content)
        self.settings_button = QPushButton("Test settings", content)
        self.settings_button.setCheckable(True)
        self.settings_button.setChecked(True)
        self.settings_button.toggled.connect(self._configuration_toggled)
        self.configuration_summary = QLabel(content)
        self.configuration_summary.setObjectName("muted")
        self.configuration_summary.setWordWrap(True)
        self.configuration_summary.hide()
        self.run_button.clicked.connect(self.run_suite)
        self.cancel_button.clicked.connect(
            lambda: self.controller.cancel_verification(self.device_id)
        )
        self.export_button.clicked.connect(self.choose_export)
        actions = QHBoxLayout()
        actions.addWidget(self.run_button)
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.export_button)
        actions.addWidget(self.settings_button)
        actions.addStretch()
        self.progress = QLabel("Ready", content)
        self.progress.setWordWrap(True)
        self.progress.setTextFormat(Qt.TextFormat.PlainText)
        self.readiness = QLabel(content)
        self.readiness.setObjectName("muted")
        self.readiness.setWordWrap(True)
        self.table = QTableWidget(0, 3, content)
        self.table.setObjectName("verificationResults")
        self.table.setAccessibleName("Automated test results")
        self.table.setHorizontalHeaderLabels(("Check", "Result", "Details"))
        self.table.horizontalHeader().setMinimumSectionSize(60)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 190)
        self.table.setColumnWidth(1, 95)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(240)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.feedback = QLabel(content)
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.hide()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(card)
        layout.addLayout(actions)
        layout.addWidget(self.configuration_summary)
        layout.addWidget(self.progress)
        layout.addWidget(self.readiness)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.feedback)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.tolerance.valueChanged.connect(lambda value: self._refresh())
        self.store.changed.connect(self._changed)
        self._refresh()

    @Slot(bool)
    def _configuration_toggled(self, visible):
        self.configuration_card.setVisible(visible)
        self.configuration_summary.setVisible(not visible)

    def on_session(self, info):
        self._connected = info.status == SessionStatus.CONNECTED
        self._capable = REQUIRED_CAPABILITIES <= info.capabilities
        if not self._connected:
            self._settings_ready = self._timing_ready = False
        self._refresh()

    def on_state(self, profile_id, state):
        if profile_id == "lumaseq":
            self._settings_ready = True
        elif profile_id == "lumaseq.timing":
            self._timing_ready = True
        self._refresh_actions()

    @Slot(str)
    def _changed(self, device_id):
        if device_id == self.device_id:
            self._refresh()

    def _refresh(self):
        update = self.store.latest(self.device_id)
        self.progress.setText(
            f"{update.status}: {update.current}" if update else "Ready to run"
        )
        if update is not None and update.run_id != self._displayed_run:
            self._displayed_run = update.run_id
            self.settings_button.setChecked(False)
        options = update.report.options if update is not None and update.report else None
        tolerance = options.tolerance_ms if options else self.tolerance.value()
        intervals = options.intervals if options else SuiteOptions().intervals
        speeds = ", ".join(f"{value:,}" for value in intervals)
        self.configuration_summary.setText(
            f"Tolerance +/-{tolerance:g} ms | Chase and pairs at {speeds} ms"
        )
        results = update.results if update else ()
        self.table.setRowCount(len(results))
        for row, result in enumerate(results):
            for col, value in enumerate((result.name, result.verdict.value, result.details)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
        self._refresh_actions()

    def _refresh_actions(self):
        update = self.store.latest(self.device_id)
        active = update is not None and update.active
        ready = self._connected and self._capable and self._settings_ready and self._timing_ready
        self.run_button.setEnabled(ready and not active)
        self.tolerance.setEnabled(not active)
        self.cancel_button.setEnabled(active and update.status != "Restoring")
        self.export_button.setEnabled(update is not None and update.report is not None)
        if not self._connected:
            text = "Board offline. Completed results remain available for export."
        elif not self._capable:
            text = "LumaSeq firmware with LED timing reports is required to run this suite."
        elif not ready:
            text = "Waiting for valid settings and timing feedback."
        elif active:
            text = "This board's manual controls are locked until restoration finishes."
        else:
            text = "Results use board-reported GPIO timing, rather than electrical measurements."
        self.readiness.setText(text)

    @Slot()
    def run_suite(self):
        if self.run_button.isEnabled():
            self.feedback.hide()
            self.controller.start_verification(
                self.device_id, SuiteOptions(tolerance_ms=self.tolerance.value()),
            )

    @Slot()
    def choose_export(self):
        update = self.store.latest(self.device_id)
        report = update.report if update else None
        if report is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export automated test results", "nodelink-test-results.csv",
            "CSV files (*.csv)",
        )
        if path:
            if not path.lower().endswith(".csv"):
                path += ".csv"
            self.export_to(path, report)

    def export_to(self, path, report=None):
        if report is None:
            update = self.store.latest(self.device_id)
            report = update.report if update else None
        if report is None:
            return False
        try:
            export_report_csv(path, report)
        except (OSError, UnicodeError, ValueError) as exc:
            self.feedback.setText(f"Could not export results: {exc}")
            self.feedback.show()
            return False
        self.feedback.setText(f"Exported test results to {path}")
        self.feedback.show()
        return True


FEATURE = FeatureDefinition(
    "automated_tests", "Automated tests", AutomatedTestsPanel,
    required_capabilities=frozenset({"lumaseq.state", "lumaseq.commands"}),
    order=20,
)
