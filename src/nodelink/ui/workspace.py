"""Feature panels owned by one board, displayed inside the main window."""

from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from nodelink.ui.feature import FeatureContext


class DeviceWorkspace(QWidget):
    def __init__(self, info, controller, features, parent=None):
        super().__init__(parent)
        self.panels = {}
        self.features = []
        self.current_feature = None
        self.stack = QStackedWidget(self)
        context = FeatureContext(info.device.id, controller)
        for feature in sorted(features, key=lambda item: (item.order, item.id)):
            if feature.required_capabilities <= info.capabilities:
                panel = feature.factory(context, self.stack)
                self.panels[feature.id] = panel
                self.features.append((feature.id, feature.title))
                self.stack.addWidget(panel)
        if self.features:
            self.set_feature(self.features[0][0])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        self.on_session(info)

    def set_feature(self, feature_id):
        if feature_id in self.panels:
            self.current_feature = feature_id
            self.stack.setCurrentWidget(self.panels[feature_id])

    def on_session(self, info):
        for panel in self.panels.values():
            panel.on_session(info)

    def on_state(self, profile_id, state):
        for panel in self.panels.values():
            panel.on_state(profile_id, state)
