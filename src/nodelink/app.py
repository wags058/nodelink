"""Application composition; extensions are discovered from their packages."""

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from nodelink.core.contracts import DeviceProfile, TransportDefinition
from nodelink.core.registry import discover_plugins
from nodelink.ui.controller import AppController
from nodelink.ui.branding import app_icon, set_taskbar_identity
from nodelink.ui.feature import FeatureDefinition
from nodelink.ui.window import MainWindow
from nodelink.ui.preferences import AppPreferences, DeviceStore
from nodelink.ui.single_instance import SingleInstance
from nodelink.ui.theme import apply_theme


def load_extensions():
    transports = discover_plugins(
        "nodelink.transports", "TRANSPORT", TransportDefinition
    )
    profiles = discover_plugins("nodelink.profiles", "PROFILE", DeviceProfile)
    features = discover_plugins("nodelink.features", "FEATURE", FeatureDefinition)
    return transports, profiles, features


def main():
    set_taskbar_identity()
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    app.setApplicationName("NodeLink")
    app.setOrganizationName("NodeLink")
    preferences = AppPreferences()
    apply_theme(app, preferences.theme)
    instance = SingleInstance(parent=app)
    try:
        if not instance.acquire():
            return 0
    except RuntimeError as exc:
        QMessageBox.information(None, "NodeLink", str(exc))
        return 1
    try:
        transports, profiles, features = load_extensions()
        controller = AppController(transports, profiles)
        window = MainWindow(
            controller, features, device_store=DeviceStore(), preferences=preferences
        )
        instance.activation_requested.connect(window.activate)
        window.show()
        return app.exec()
    finally:
        instance.close()
