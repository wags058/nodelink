"""Per-device event history with a frozen view and CSV export."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from nodelink.core.diagnostics import export_csv
from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.widgets import wrapped_label


class EventTableModel(QAbstractTableModel):
    HEADERS = ("Time (UTC)", "Event", "Profile", "Details")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.events = ()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.events)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.events):
            return None
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        event = self.events[index.row()]
        timestamp = event.timestamp_utc
        if role == Qt.ItemDataRole.DisplayRole:
            timestamp = timestamp.replace("T", " ").removesuffix("+00:00")
        values = (timestamp, event.kind, event.profile_id or "-", event.message)
        return values[index.column()]

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def replace(self, events):
        if self.events == events:
            return
        self.beginResetModel()
        self.events = events
        self.endResetModel()


class DiagnosticsPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.device_id = context.device_id
        self.store = context.controller.diagnostics
        title = QLabel("Diagnostics", self)
        title.setObjectName("pageTitle")
        description = wrapped_label(
            "Connection activity, commands, reported state, and errors for this board.",
            self,
            role="muted",
        )

        self.pause_button = QPushButton("Pause view", self)
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self._pause_changed)
        self.clear_button = QPushButton("Clear log", self)
        self.clear_button.clicked.connect(self.clear_log)
        self.export_button = QPushButton("Export CSV", self)
        self.export_button.clicked.connect(self.choose_export)
        self.count_label = QLabel(self)
        self.count_label.setObjectName("muted")
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.pause_button)
        toolbar.addWidget(self.clear_button)
        toolbar.addWidget(self.export_button)
        toolbar.addStretch()
        toolbar.addWidget(self.count_label)

        self.model = EventTableModel(self)
        self.table = QTableView(self)
        self.table.setObjectName("diagnosticEvents")
        self.table.setAccessibleName("Device diagnostic events")
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setMinimumSectionSize(60)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 180)
        self.table.setColumnWidth(1, 135)
        self.table.setColumnWidth(2, 80)
        note = wrapped_label(
            f"Latest {self.store.history.limit:,} events per board, retained until NodeLink closes. "
            "Pause freezes the view while recording continues. Export saves the displayed rows.",
            self,
            role="muted",
        )
        self.feedback = wrapped_label("", self, role="muted")
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(toolbar)
        layout.addWidget(self.table, 1)
        layout.addWidget(note)
        layout.addWidget(self.feedback)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(100)
        self._refresh_timer.timeout.connect(self.refresh)
        self.store.changed.connect(self._events_changed)
        self.refresh()

    @Slot(str)
    def _events_changed(self, device_id):
        if device_id == self.device_id and self.isVisible() and not self.pause_button.isChecked():
            if not self._refresh_timer.isActive():
                self._refresh_timer.start()

    @Slot()
    def refresh(self):
        if self.pause_button.isChecked():
            return
        self._refresh_timer.stop()
        scrollbar = self.table.verticalScrollBar()
        follow = scrollbar.value() == scrollbar.maximum()
        self.model.replace(self.store.snapshot(self.device_id))
        self._update_count()
        if follow:
            self.table.scrollToBottom()

    def _update_count(self):
        count = len(self.model.events)
        mode = "view paused" if self.pause_button.isChecked() else "recording"
        self.count_label.setText(f"{count:,} events | {mode}")
        self.export_button.setEnabled(count > 0)

    @Slot(bool)
    def _pause_changed(self, paused):
        if paused:
            # Include queued visible events before taking the frozen snapshot.
            self._refresh_timer.stop()
            self.model.replace(self.store.snapshot(self.device_id))
        else:
            self.refresh()
        self.pause_button.setText("Resume view" if paused else "Pause view")
        self._update_count()

    @Slot()
    def clear_log(self):
        self._refresh_timer.stop()
        self.store.clear(self.device_id)
        self.model.replace(())
        self._update_count()
        self.feedback.hide()

    @Slot()
    def choose_export(self):
        if not self.pause_button.isChecked():
            self.refresh()
        # Take the snapshot before opening the native save dialog.
        events = self.model.events
        if not events:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export device diagnostics",
            "nodelink-diagnostics.csv",
            "CSV files (*.csv)",
        )
        if path:
            if not path.lower().endswith(".csv"):
                path += ".csv"
            self.export_to(path, events)

    def export_to(self, path, events=None):
        snapshot = self.model.events if events is None else events
        try:
            export_csv(path, snapshot)
        except (OSError, UnicodeError, ValueError) as exc:
            self.feedback.setText(f"Could not export diagnostics: {exc}")
            self.feedback.show()
            return False
        self.feedback.setText(f"Exported {len(snapshot):,} events to {path}")
        self.feedback.show()
        return True

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event):
        self._refresh_timer.stop()
        super().hideEvent(event)


FEATURE = FeatureDefinition(
    "diagnostics", "Diagnostics", DiagnosticsPanel, order=90, available_offline=True
)
