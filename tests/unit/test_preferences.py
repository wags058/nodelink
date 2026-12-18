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
    store.settings.setValue(
        store.KEY,
        json.dumps(
            [
                {"id": "missing fields"},
                {"id": 7},
                None,
                {"id": "fake:a", "name": "Board A", "address": "A", "transport": "fake"},
            ]
        ),
    )
    assert store.load() == [FakeTransport().devices[0]]


def test_appearance_persists_without_changing_remembered_devices(tmp_path):
    from nodelink.ui.preferences import AppPreferences

    path = str(tmp_path / "preferences.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    devices = DeviceStore(settings)
    devices.save(FakeTransport().devices)
    preferences = AppPreferences(settings)
    assert preferences.theme == "light"
    preferences.theme = "dark"
    reopened = AppPreferences(QSettings(path, QSettings.Format.IniFormat))
    assert reopened.theme == "dark"
    assert devices.load() == FakeTransport().devices
    reopened.theme = "light"
    assert preferences.theme == "light"


def test_unknown_saved_appearance_falls_back_to_light(tmp_path):
    from nodelink.ui.preferences import AppPreferences

    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    preferences = AppPreferences(settings)
    for value in ("unknown", "", None, 77, ["dark"]):
        settings.setValue(preferences.THEME_KEY, value)
        assert preferences.theme == "light"


def test_invalid_appearance_is_rejected(tmp_path):
    import pytest

    from nodelink.ui.preferences import AppPreferences

    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    preferences = AppPreferences(settings)
    with pytest.raises(ValueError):
        preferences.theme = "unknown"
    assert preferences.theme == "light"
