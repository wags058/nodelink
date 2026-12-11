"""Remember device identities, without OS pairing or automatic connections."""

import json
from dataclasses import asdict

from PySide6.QtCore import QSettings

from nodelink.core.contracts import DeviceInfo


class DeviceStore:
    KEY = "devices/known"

    def __init__(self, settings=None):
        self.settings = settings if settings is not None else QSettings()

    def load(self):
        try:
            records = json.loads(self.settings.value(self.KEY, "[]"))
        except (TypeError, ValueError):
            return []
        if not isinstance(records, list):
            return []
        devices = {}
        for record in records:
            if not isinstance(record, dict):
                continue
            fields = ("id", "name", "address", "transport")
            if all(isinstance(record.get(key), str) and record[key] for key in fields):
                device = DeviceInfo(**{key: record[key] for key in fields})
                devices[device.id] = device
        return list(devices.values())

    def save(self, devices):
        self.settings.setValue(self.KEY, json.dumps([asdict(item) for item in devices]))
        self.settings.sync()
