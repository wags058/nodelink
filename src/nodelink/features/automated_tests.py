"""Project pytest suites inside the Automated tests feature tab."""

from PySide6.QtWidgets import QVBoxLayout

from nodelink.ui.feature import FeatureDefinition, FeaturePanel
from nodelink.ui.project_tests import ProjectTestsPanel


class AutomatedTestsPanel(FeaturePanel):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.project_panel = ProjectTestsPanel(context.controller.project_tests, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.project_panel)

    def on_session(self, info):
        self.project_panel.refresh()


FEATURE = FeatureDefinition(
    "automated_tests", "Automated tests", AutomatedTestsPanel,
    required_capabilities=frozenset({"lumaseq.state", "lumaseq.commands"}),
    order=20,
)
