"""A lightweight four-channel timing preview, painted with Qt."""

from time import monotonic

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from nodelink.features._lumaseq_preview_model import (
    HISTORY_WINDOW_MS,
    PreviewClock,
    pattern_steps,
)
from nodelink.features._lumaseq_reported_model import ReportedClock

TARGET_FPS = 60
FRAME_PERIOD_S = 1.0 / TARGET_FPS

COLORS = ("#49d9d0", "#f4c66b", "#a797ff", "#ff8f9c")


class LumaSeqWaveform(QWidget):
    def __init__(self, parent=None, *, clock=None):
        super().__init__(parent)
        self.setObjectName("patternPreview")
        self.setAccessibleName("Four LED timing preview")
        self.setAccessibleDescription(
            "Illustrative timing derived from board settings. Hardware LED phase is not synchronized."
        )
        self.setMinimumHeight(284)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._clock = monotonic if clock is None else clock
        self.telemetry_enabled = False
        self.model = PreviewClock(self._clock)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.setInterval(round(1000 / TARGET_FPS))
        self._next_frame_at = None
        self.timer.timeout.connect(self._animate)

    def sizeHint(self):
        return QSize(720, 310)

    def set_timing_available(self, enabled):
        if self.telemetry_enabled == enabled:
            return
        state = self.model.state
        self.telemetry_enabled = enabled
        self.model = ReportedClock(self._clock) if enabled else PreviewClock(self._clock)
        self.setAccessibleName(
            "Firmware-reported LED timing" if enabled else "Four LED timing preview"
        )
        self.setAccessibleDescription(
            "Firmware-timestamped LED edges; a separate viewport scrolls at a 60 FPS target."
            if enabled
            else "Illustrative timing derived from board settings. Hardware LED phase is not synchronized."
        )
        if state is not None:
            self.model.observe(state)
        self._sync_timer()
        self.update()

    def set_timing(self, sample):
        if self.telemetry_enabled:
            self.model.observe_timing(sample)
            self._sync_timer()
            if not self.timer.isActive():
                self.update()

    def set_state(self, state):
        self.model.observe(state)
        self._sync_timer()
        self.update()

    def clear(self):
        self.model.clear()
        self._sync_timer()
        self.update()

    def _animate(self):
        self.update()
        state = self.model.state
        running = (
            (self.model.sample is not None and self.model.sample.running and not self.model.stale)
            if self.telemetry_enabled
            else state is not None and state.running
        )
        if not self.isVisible() or not running:
            self.timer.stop()
            self._next_frame_at = None
            return
        # Alternate millisecond delays against a fractional 60 Hz deadline.
        # Late frames are skipped rather than queued in a catch-up burst.
        now = monotonic()
        deadline = (self._next_frame_at or now) + FRAME_PERIOD_S
        if deadline <= now:
            deadline = now + FRAME_PERIOD_S
        self._next_frame_at = deadline
        self.timer.start(max(1, round((deadline - now) * 1000)))

    def _sync_timer(self):
        state = self.model.state
        if self.telemetry_enabled:
            running = (
                self.model.sample is not None and self.model.sample.running and not self.model.stale
            )
        else:
            running = state is not None and state.running
        if self.isVisible() and running:
            if not self.timer.isActive():
                self._next_frame_at = monotonic() + FRAME_PERIOD_S
                self.timer.start(round(1000 / TARGET_FPS))
        else:
            self.timer.stop()
            self._next_frame_at = None

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _font(size, *, bold=False, mono=False):
        font = QFont("Consolas" if mono else "Segoe UI")
        font.setPointSizeF(size)
        font.setBold(bold)
        return font

    @staticmethod
    def _glow(painter, point, color, radius=13):
        gradient = QRadialGradient(point, radius)
        center = QColor(color)
        center.setAlpha(85)
        edge = QColor(color)
        edge.setAlpha(0)
        gradient.setColorAt(0, center)
        gradient.setColorAt(1, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(point, radius, radius)

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter):
        width, height = float(self.width()), float(self.height())
        outer = QRectF(0.5, 0.5, width - 1, height - 1)
        gradient = QLinearGradient(0, 0, width, height)
        gradient.setColorAt(0, QColor("#14293b"))
        gradient.setColorAt(1, QColor("#101c2e"))
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor("#2b4055"), 1))
        painter.drawRoundedRect(outer, 13, 13)

        frame = self.model.snapshot()
        state = frame.state
        known = frame.mask is not None
        if self.telemetry_enabled:
            sample = self.model.sample
            stale = self.model.stale
            running = sample is not None and sample.running and not stale
            title = "LED timing / board reports"
            subtitle = "Board timestamps / smooth scrolling"
            status = (
                "WAITING"
                if sample is None
                else "STALE"
                if stale
                else "RUNNING"
                if sample.running
                else "STOPPED"
            )
        else:
            running = state is not None and state.running
            title = "Pattern preview / scrolling history"
            subtitle = "Derived timing / hardware phase is not synchronized"
            status = "RUNNING" if running else "STOPPED" if state else "NO STATE"
        painter.setFont(self._font(12, bold=True))
        painter.setPen(QColor("#edf5fc"))
        painter.drawText(QRectF(22, 15, width - 44, 24), Qt.AlignmentFlag.AlignLeft, title)
        painter.setFont(self._font(8))
        painter.setPen(QColor("#8fa5bb"))
        painter.drawText(QRectF(22, 42, width - 44, 18), Qt.AlignmentFlag.AlignLeft, subtitle)
        badge = QRectF(width - 116, 17, 94, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#153e42" if running else "#273747"))
        painter.drawRoundedRect(badge, 12, 12)
        painter.setFont(self._font(8, bold=True))
        painter.setPen(QColor("#73e5d6" if running else "#9eafc0"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, status)

        left, right = 91.0, width - 25.0
        top, bottom = 78.0, height - 59.0
        row_height = (bottom - top) / 4.0
        plot_width = max(1.0, right - left)
        elapsed = self.model.view_time_ms if self.telemetry_enabled else frame.time_ms
        window_start = elapsed - HISTORY_WINDOW_MS
        mask = frame.mask or 0

        def x_at(time_ms):
            return left + (time_ms - window_start) / HISTORY_WINDOW_MS * plot_width

        # Empty lanes stay empty until time has actually elapsed.
        painter.setPen(Qt.PenStyle.NoPen)
        for row in range(4):
            if row % 2 == 0:
                painter.setBrush(QColor("#162a3d"))
                painter.drawRoundedRect(
                    QRectF(left - 7, top + row * row_height, plot_width + 14, row_height), 5, 5
                )
        grid = QPen(QColor("#304357"), 1, Qt.PenStyle.DotLine)
        painter.setPen(grid)
        for division in range(9):
            x = left + division / 8 * plot_width
            painter.drawLine(QPointF(x, top - 7), QPointF(x, bottom + 4))

        # Changes mark the boundary between old and newly applied settings.
        last_label_x = -1000.0
        for marker in frame.markers:
            x = x_at(marker.time_ms)
            if not left <= x <= right:
                continue
            painter.setPen(QPen(QColor("#7894ad"), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, top - 7), QPointF(x, bottom + 4))
            if x - last_label_x > 118 and x < right - 95:
                painter.setFont(self._font(7, mono=True))
                painter.setPen(QColor("#a2b9cd"))
                painter.drawText(
                    QRectF(x + 5, top - 23, 150, 15), Qt.AlignmentFlag.AlignLeft, marker.label
                )
                last_label_x = x

        segments = frame.segments
        for row, color_hex in enumerate(COLORS):
            color = QColor(color_hex)
            mid = top + (row + 0.5) * row_height
            high, low = mid - 11, mid + 11
            on = bool(mask & (1 << row))
            dot = QPointF(25, mid - 5)
            if on:
                self._glow(painter, dot, color)
            painter.setPen(QPen(color if on else QColor("#4d6276"), 1))
            painter.setBrush(color if on else QColor("#203245"))
            painter.drawEllipse(dot, 4, 4)
            painter.setFont(self._font(8, bold=True))
            painter.setPen(QColor("#d6e2ed"))
            painter.drawText(QRectF(37, mid - 15, 50, 18), Qt.AlignmentFlag.AlignLeft, f"LED {row}")
            painter.setFont(self._font(7, mono=True))
            painter.setPen(color if on else QColor("#6b8196"))
            painter.drawText(
                QRectF(37, mid + 3, 45, 16),
                Qt.AlignmentFlag.AlignLeft,
                "?" if not known else "ON" if on else "OFF",
            )

            path = QPainterPath()
            started = False
            previous_end = None
            for start_ms, end_ms, sample_mask in segments:
                x1, x2 = max(left, x_at(start_ms)), min(right, x_at(end_ms))
                if x2 <= x1:
                    continue
                y = high if sample_mask & (1 << row) else low
                if not started or (previous_end is not None and start_ms > previous_end + 1e-7):
                    path.moveTo(x1, y)
                    started = True
                else:
                    path.lineTo(x1, y)
                path.lineTo(x2, y)
                previous_end = end_ms
                if y == high:
                    fill = QColor(color)
                    fill.setAlpha(20 if running else 8)
                    painter.fillRect(QRectF(x1, high, max(0, x2 - x1), low - high), fill)
            # Include a transition received exactly at NOW, without inventing
            # any segment to its right.
            if started and known and previous_end >= frame.time_ms - 1e-7:
                path.lineTo(x_at(frame.time_ms), high if mask & (1 << row) else low)
            trace = QColor(color)
            trace.setAlpha(245 if running else 115)
            painter.setPen(
                QPen(
                    trace,
                    2.1,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            if known and (state is not None or self.telemetry_enabled):
                latest_x = x_at(frame.time_ms) if self.telemetry_enabled else right
                point = QPointF(latest_x, high if on else low)
                if running:
                    self._glow(painter, point, color, 10)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color if running else QColor("#647c90"))
                painter.drawEllipse(point, 3, 3)

        if state is not None:
            painter.setPen(QPen(QColor("#d5f5f4" if running else "#647c90"), 1.2))
            painter.drawLine(QPointF(right, top - 7), QPointF(right, bottom + 6))
        painter.setFont(self._font(7.5, mono=True))
        painter.setPen(QColor("#8fa5bb"))
        for division in range(0, 9, 2):
            x = left + division / 8 * plot_width
            age = int(-HISTORY_WINDOW_MS + division / 8 * HISTORY_WINDOW_MS)
            label = "NOW" if age == 0 else str(age)
            if division == 0:
                x += 16
            elif division == 8:
                x -= 16
            painter.drawText(
                QRectF(x - 29, bottom + 12, 58, 18), Qt.AlignmentFlag.AlignCenter, label
            )
        painter.setFont(self._font(7.5))
        painter.setPen(QColor("#6f879e"))
        painter.drawText(
            QRectF(22, height - 23, width - 44, 16),
            Qt.AlignmentFlag.AlignLeft,
            "AGE (ms)   /   HIGH = ON",
        )
        if state is not None:
            cycle_ms = len(pattern_steps(state.mode)) * state.interval_ms
            painter.setFont(self._font(7.5, mono=True))
            painter.setPen(QColor("#9eb1c4"))
            if self.telemetry_enabled and self.model.sample is not None:
                text = f"Board: {self.model.sample.uptime_ms} ms | {self.model.missing_reports} missing"
            else:
                text = f"8s history   |   {cycle_ms / 1000:.2f}s / cycle"
            painter.drawText(
                QRectF(200, height - 23, width - 223, 16), Qt.AlignmentFlag.AlignRight, text
            )
