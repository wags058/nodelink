"""Lightweight, theme-aware telemetry gauges and bounded source-time graphs."""

from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from nodelink.ui.widgets import wrapped_label


class MetricGauge(QWidget):
    def __init__(self, kind, accent, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.accent = QColor(accent)
        self.value = None
        self.live = False
        self.setFixedHeight(100)

    def set_value(self, value, live):
        self.value, self.live = value, live
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = self.accent if self.live else self.palette().color(QPalette.ColorRole.Mid)
        track = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        track.setAlpha(25)
        painter.setPen(Qt.PenStyle.NoPen)
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "temperature":
            cy -= 6
            painter.setBrush(track)
            painter.drawRoundedRect(QRectF(cx - 13, cy - 45, 26, 70), 13, 13)
            painter.drawEllipse(QRectF(cx - 22, cy + 12, 44, 44))
            # Temperature card receives Fahrenheit; retain the same physical
            # thermometer range of 32-212 F (0-100 C).
            level = max(0, min(1, (self.value - 32) / 180)) if self.value is not None else 0
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx - 15, cy + 19, 30, 30))
            if self.value is not None:
                height = 8 + level * 56
                painter.drawRoundedRect(QRectF(cx - 6, cy + 29 - height, 12, height), 6, 6)
            for step in range(5):
                y = cy - 34 + step * 13
                painter.setPen(QPen(track, 2))
                painter.drawLine(int(cx + 20), int(y), int(cx + 29), int(y))
        elif self.kind == "voltage":
            rect = QRectF(cx - 65, cy - 41, 130, 130)
            painter.setPen(QPen(track, 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(rect, 30 * 16, 120 * 16)
            level = max(0, min(1, ((self.value or 1.6) - 1.6) / 2.0))
            painter.setPen(QPen(color, 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if self.value is not None:
                painter.drawArc(rect, 150 * 16, -int(level * 120 * 16))
            painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
            painter.drawText(
                QRectF(cx - 75, cy + 29, 55, 20), Qt.AlignmentFlag.AlignCenter, "1.6 V"
            )
            painter.drawText(
                QRectF(cx + 20, cy + 29, 55, 20), Qt.AlignmentFlag.AlignCenter, "3.6 V"
            )
        else:
            level = 0 if self.value is None else max(0, min(5, int((self.value + 100) / 12) + 1))
            for bar in range(5):
                height = 20 + bar * 14
                painter.setBrush(color if bar < level else track)
                painter.drawRoundedRect(
                    QRectF(cx - 64 + bar * 27, cy + 38 - height, 19, height), 5, 5
                )


class HistoryGraph(QWidget):
    def __init__(self, accent, span, parent=None):
        super().__init__(parent)
        self.points = deque(maxlen=180)
        self.accent = QColor(accent)
        self.minimum_span = span
        self.setMinimumHeight(60)

    def add(self, uptime, value):
        self.points.append((uptime, value))
        while self.points and uptime - self.points[0][0] > 60000:
            self.points.popleft()
        self.update()

    def clear(self):
        self.points.clear()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2, 4, self.width() - 4, self.height() - 8)
        muted = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        muted.setAlpha(35)
        painter.setPen(QPen(muted, 1))
        for fraction in (0.25, 0.75):
            y = rect.top() + rect.height() * fraction
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
        values = [v for _, v in self.points if v is not None]
        if not values:
            painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Waiting for samples")
            return
        low, high = min(values), max(values)
        padding = max(self.minimum_span, high - low) * 0.25
        low, high = low - padding, high + padding
        latest = self.points[-1][0]
        path = QPainterPath()
        previous = None
        for uptime, value in self.points:
            if value is None:
                previous = None
                continue
            x = rect.left() + (uptime - latest + 60000) / 60000 * rect.width()
            y = rect.bottom() - (value - low) / (high - low) * rect.height()
            if previous is None or uptime - previous > 2500:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
            previous = uptime
        painter.setPen(QPen(self.accent, 2.5))
        painter.drawPath(path)
        uptime, value = self.points[-1]
        if value is not None:
            y = rect.bottom() - (value - low) / (high - low) * rect.height()
            painter.setBrush(self.accent)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(rect.right() - 3, y - 3, 6, 6))


class MetricCard(QFrame):
    def __init__(self, title, subtitle, kind, accent, unit, decimals, span, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(150)
        self.unit, self.decimals = unit, decimals
        heading = QLabel(title, self)
        heading.setObjectName("cardTitle")
        heading.setFixedHeight(24)
        caption = wrapped_label(subtitle, self, role="muted")
        caption.setFixedHeight(36)
        self.gauge = MetricGauge(kind, accent, self)
        self.value_label = QLabel("--", self)
        font = self.value_label.font()
        font.setPointSize(23)
        font.setBold(True)
        self.value_label.setFont(font)
        self.value_label.setStyleSheet("font-size: 20pt; font-weight: 600;")
        self.value_label.setFixedHeight(40)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_label = QLabel("Waiting", self)
        self.state_label.setObjectName("muted")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chart = HistoryGraph(accent, span, self)
        self.statistics = wrapped_label("No samples yet", self, role="muted")
        history_title = QLabel("Last 60 seconds", self)
        history_title.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 18, 16, 16)
        layout.setSpacing(6)
        for widget in (
            heading,
            caption,
            self.gauge,
            self.value_label,
            self.state_label,
            history_title,
            self.chart,
            self.statistics,
        ):
            layout.addWidget(widget)
        layout.addStretch()

    def accept(self, uptime, value):
        self.chart.add(uptime, value)

    def display(self, value, live, state):
        self.gauge.set_value(value, live and value is not None)
        self.value_label.setText(
            "--" if value is None else f"{value:.{self.decimals}f} {self.unit}"
        )
        self.state_label.setText(state if value is not None else "Unavailable" if live else state)
        values = [v for _, v in self.chart.points if v is not None]
        self.statistics.setText(
            f"Min {min(values):.{self.decimals}f}  |  Max {max(values):.{self.decimals}f} {self.unit}"
            if values
            else "No samples yet"
        )

    def clear(self):
        self.chart.clear()
        self.display(None, False, "Waiting")
