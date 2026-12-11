"""Project test controls shared by the application page and board feature tab."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)


class ProjectTestsPanel(QWidget):
    def __init__(self, runner, parent=None):
        super().__init__(parent)
        self.runner = runner
        self._shown_output = None
        self._shown_results = None
        self.mode_combo = QComboBox(self)
        self.mode_combo.setAccessibleName("Test suite")
        for label, value in (("All tests", "all"), ("Unit tests", "unit"),
                             ("GUI tests", "gui"), ("Hardware tests", "hardware")):
            self.mode_combo.addItem(label, value)
        self.include_hardware = QCheckBox("Include hardware tests", self)
        self.address = QLineEdit(self)
        self.address.setPlaceholderText("Exact board Bluetooth address")
        self.address.setAccessibleName("Hardware test board address")
        self.description = QLabel(self)
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        self.readiness = QLabel(self)
        self.readiness.setWordWrap(True)
        self.readiness.setTextFormat(Qt.TextFormat.PlainText)
        self.run_button = QPushButton("Run suite", self)
        self.run_button.setObjectName("primary")
        self.cancel_button = QPushButton("Cancel", self)
        self.export_button = QPushButton("Export CSV", self)
        self.progress = QLabel(self)
        self.progress.setWordWrap(True)
        self.progress.setTextFormat(Qt.TextFormat.PlainText)
        self.table = QTableWidget(0, 4, self)
        self.table.setAccessibleName("Project test results")
        self.table.setHorizontalHeaderLabels(("Test", "Result", "Seconds", "Details"))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 75)
        self.table.setColumnWidth(2, 60)
        self.table.setColumnWidth(3, 140)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(120)
        self.output = QPlainTextEdit(self)
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(3000)
        self.output.setAccessibleName("pytest output")
        self.output.setMinimumHeight(90)
        self.feedback = QLabel(self)
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.hide()
        selection = QHBoxLayout()
        selection.addWidget(QLabel("Suite", self))
        selection.addWidget(self.mode_combo)
        selection.addWidget(self.include_hardware)
        selection.addStretch()
        actions = QHBoxLayout()
        for button in (self.run_button, self.cancel_button, self.export_button):
            actions.addWidget(button)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addLayout(selection)
        layout.addWidget(self.address)
        layout.addWidget(self.description)
        layout.addWidget(self.readiness)
        layout.addLayout(actions)
        layout.addWidget(self.progress)
        layout.addWidget(self.table, 2)
        layout.addWidget(QLabel("Live pytest output", self))
        layout.addWidget(self.output, 1)
        layout.addWidget(self.feedback)
        self.mode_combo.currentIndexChanged.connect(self.refresh)
        self.include_hardware.toggled.connect(self.refresh)
        self.address.textChanged.connect(self.refresh)
        self.run_button.clicked.connect(self.run_suite)
        self.cancel_button.clicked.connect(runner.cancel)
        self.export_button.clicked.connect(self.choose_export)
        runner.changed.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        runner = self.runner
        mode = self.mode_combo.currentData()
        self.include_hardware.setVisible(mode == "all")
        hardware = mode == "hardware" or (mode == "all" and self.include_hardware.isChecked())
        self.address.setVisible(hardware)
        descriptions = {
            "all": "Runs the project test suite. Hardware tests are skipped unless included explicitly.",
            "unit": "Checks application logic with simulated devices. No board is needed.",
            "gui": "Checks buttons, navigation, and UI behavior in a separate offscreen window. No board is needed.",
            "hardware": "Tests one physical board and changes its LEDs/settings. Disconnect it from NodeLink first. "
                        "Leave board buttons alone during the run.",
        }
        self.description.setText(descriptions[mode])
        reason = runner.readiness(mode, self.address.text(), self.include_hardware.isChecked())
        self.readiness.setText(reason)
        self.readiness.setVisible(bool(reason))
        self.run_button.setEnabled(not runner.active and not reason)
        self.run_button.setToolTip(reason)
        self.cancel_button.setEnabled(runner.active and not runner.cancelled)
        self.export_button.setEnabled(bool(runner.results) and not runner.active)
        for widget in (self.mode_combo, self.include_hardware, self.address):
            widget.setEnabled(not runner.active)
        self.progress.setText(runner.status)
        if self._shown_results != runner.results:
            self._shown_results = list(runner.results)
            self.table.setRowCount(len(runner.results))
            for row, result in enumerate(runner.results):
                for col, value in enumerate((result.name, result.outcome, result.duration, result.details)):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.table.setItem(row, col, item)
        if self._shown_output != runner.output:
            self._shown_output = runner.output
            self.output.setPlainText(runner.output)
            self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())

    def run_suite(self):
        self.feedback.hide()
        self.runner.start(self.mode_combo.currentData(), self.address.text(),
                          self.include_hardware.isChecked())

    def choose_export(self):
        if not self.runner.results or self.runner.active:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export project test results", "nodelink-pytest-results.csv", "CSV files (*.csv)"
        )
        if path:
            self.export_to(path if path.lower().endswith(".csv") else path + ".csv")

    def export_to(self, path):
        try:
            self.runner.export_csv(path)
        except (OSError, UnicodeError, ValueError) as exc:
            self.feedback.setText("Could not export results: " + str(exc))
            self.feedback.show()
            return False
        self.feedback.setText("Exported test results to " + str(path))
        self.feedback.show()
        return True
