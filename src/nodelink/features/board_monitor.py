"""Live device-originated temperature, MCU supply voltage, and received signal strength."""

import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from nodelink.core.contracts import SessionStatus
from nodelink.features._monitor_visuals import MetricCard
from nodelink.protocols.board_monitor import BoardSample, newer_sample
from nodelink.ui.feature import FeatureDefinition, FeaturePanel


def _fahrenheit(value):
    return None if value is None else value * 9 / 5 + 32


class BoardMonitorPanel(FeaturePanel):
    STALE_SECONDS = 3.5

    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.connected = False
        self.latest = None
        self.received_at = None
        content = QWidget(self)
        title = QLabel("Board monitor", content)
        title.setObjectName("featureTitle")
        description = QLabel("Live readings measured by the board and sent over Bluetooth.", content)
        description.setObjectName("muted")
        description.setWordWrap(True)
        self.temperature = MetricCard("Temperature", "Inside the MCU", "temperature",
                                      "#f5a65b", "°F", 2, 3.6, content)
        self.voltage = MetricCard("Supply voltage", "MCU VDD · not USB voltage", "voltage",
                                  "#36c7af", "V", 3, 0.05, content)
        self.rssi = MetricCard("Radio link", "Signal received by the board", "rssi",
                               "#6aaaf0", "dBm", 0, 8, content)
        self.status = QLabel("Waiting for device telemetry", content)
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        note = QLabel(
            "Samples arrive about once per second. Temperature is the chip temperature; "
            "RSSI describes the board's received signal, not a distance measurement.", content,
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        for card in (self.temperature, self.voltage, self.rssi):
            cards.addWidget(card, 1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(14)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(cards)
        layout.addWidget(self.status)
        layout.addWidget(note)
        layout.addStretch()
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)

    def on_session(self, info):
        connected = info.status == SessionStatus.CONNECTED
        if not connected or not self.connected:
            self.latest = self.received_at = None
            for card in (self.temperature, self.voltage, self.rssi):
                card.clear()
        self.connected = connected
        self.refresh()

    def on_state(self, profile_id, state):
        if profile_id != "board.monitor" or not isinstance(state, BoardSample) or not self.connected:
            return
        if self.latest is not None and not newer_sample(state, self.latest):
            return
        self.latest = state
        self.received_at = time.monotonic()
        for card, value in zip((self.temperature, self.voltage, self.rssi),
                               (_fahrenheit(state.temperature_c), state.supply_v, state.rssi_dbm)):
            card.accept(state.uptime_ms, value)
        self.refresh()

    def refresh(self):
        if not self.connected:
            self.status.setText("Board offline")
            return
        if self.latest is None:
            self.status.setText("Waiting for device telemetry")
            return
        age = max(0, time.monotonic() - self.received_at)
        live = age <= self.STALE_SECONDS
        label = "Live" if live else "Stale"
        self.temperature.display(_fahrenheit(self.latest.temperature_c), live, label)
        self.voltage.display(self.latest.supply_v, live, label)
        rssi = self.latest.rssi_dbm
        quality = ("Strong" if rssi >= -60 else "Fair" if rssi >= -80 else "Weak") if rssi is not None else ""
        self.rssi.display(rssi, live, f"Live · {quality}" if live else "Stale")
        self.status.setText(
            f"{label} · Last received {age:.1f}s ago · Board uptime {self.latest.uptime_ms / 1000:,.1f}s"
            f" · Sample {self.latest.sequence}"
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)


FEATURE = FeatureDefinition(
    "board_monitor", "Board monitor", BoardMonitorPanel,
    required_capabilities=frozenset({"board.monitor"}), order=15,
)
