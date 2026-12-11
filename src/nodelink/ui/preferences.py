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


class AppPreferences:
    """Global preferences stored separately from remembered device identities."""

    THEME_KEY = "appearance/theme"

    def __init__(self, settings=None):
        self.settings = settings if settings is not None else QSettings()

    @property
    def theme(self):
        value = self.settings.value(self.THEME_KEY, "light")
        return value if isinstance(value, str) and value in ("light", "dark") else "light"

    @theme.setter
    def theme(self, value):
        if value not in ("light", "dark"):
            raise ValueError("Appearance must be light or dark.")
        self.settings.setValue(self.THEME_KEY, value)
        self.settings.sync()
