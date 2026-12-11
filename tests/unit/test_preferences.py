import json

from PySide6.QtCore import QSettings

from nodelink.ui.preferences import DeviceStore
from tests.fakes import FakeTransport


def test_devices_round_trip_without_connection_state(tmp_path):
    path = str(tmp_path / "devices.ini")
    store = DeviceStore(QSettings(path, QSettings.Format.IniFormat))
    store.save(FakeTransport().devices)
    restored = DeviceStore(QSettings(path, QSettings.Format.IniFormat)).load()
    assert restored == FakeTransport().devices


def test_invalid_saved_records_are_ignored(tmp_path):
    store = DeviceStore(QSettings(str(tmp_path / "devices.ini"), QSettings.Format.IniFormat))
    store.settings.setValue(store.KEY, "invalid json")
    assert store.load() == []
    store.settings.setValue(store.KEY, json.dumps([
        {"id": "missing fields"}, {"id": 7}, None,
        {"id": "fake:a", "name": "Board A", "address": "A", "transport": "fake"},
    ]))
    assert store.load() == [FakeTransport().devices[0]]
