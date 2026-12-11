"""GUI-thread suite progress retained independently of feature-panel lifetime."""

from PySide6.QtCore import QObject, Signal, Slot
from nodelink.verification.results import SuiteUpdate


class VerificationStore(QObject):
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._updates = {}

    def latest(self, device_id):
        return self._updates.get(device_id)

    def active(self, device_id):
        update = self.latest(device_id)
        return update is not None and update.active

    def begin(self, device_id, run_id):
        if self.active(device_id):
            return False
        self._updates[device_id] = SuiteUpdate(device_id, run_id, "Starting", "Starting tests")
        self.changed.emit(device_id)
        return True

    @Slot(object)
    def record(self, update):
        current = self.latest(update.device_id)
        if current is not None and current.run_id != update.run_id:
            return
        self._updates[update.device_id] = update
        self.changed.emit(update.device_id)
