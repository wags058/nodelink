"""The small interface implemented by each feature tab."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from nodelink.core.contracts import SessionInfo

if TYPE_CHECKING:
    from nodelink.ui.controller import AppController


@dataclass(frozen=True)
class FeatureContext:
    device_id: str
    controller: AppController

    def send_command(self, profile_id: str, payload: bytes):
        self.controller.send_command(self.device_id, profile_id, payload)

    def send_commands(self, profile_id: str, payloads):
        self.controller.send_commands(self.device_id, profile_id, payloads)


class FeaturePanel(QWidget):
    def on_session(self, info: SessionInfo):
        pass

    def on_state(self, profile_id: str, state: object):
        pass


class RefreshingFeaturePanel(FeaturePanel):
    """Refresh visible telemetry panels; keep hidden panels from polling."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)


@dataclass(frozen=True)
class FeatureDefinition:
    id: str
    title: str
    factory: Callable[[FeatureContext, QWidget | None], FeaturePanel]
    required_capabilities: frozenset[str] = field(default_factory=frozenset)
    order: int = 100
    available_offline: bool = False
