"""GUI-thread ownership of diagnostic history received from the worker."""

from PySide6.QtCore import QObject, Signal, Slot

from nodelink.core.diagnostics import DiagnosticHistory


class DiagnosticsStore(QObject):
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.history = DiagnosticHistory()

    @Slot(object)
    def record(self, event):
        self.history.append(event)
        self.changed.emit(event.device_id)

    def snapshot(self, device_id):
        return self.history.snapshot(device_id)

    def clear(self, device_id):
        self.history.clear(device_id)
        self.changed.emit(device_id)
