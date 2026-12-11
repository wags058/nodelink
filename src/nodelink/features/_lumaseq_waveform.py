"""A lightweight four-channel timing preview, painted with Qt."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from nodelink.features._lumaseq_preview_model import (
    HISTORY_WINDOW_MS, PreviewClock, pattern_steps,
)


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
        self.model = PreviewClock() if clock is None else PreviewClock(clock)
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.update)

    def sizeHint(self):
        return QSize(720, 310)

    def set_state(self, state):
        self.model.observe(state)
        self._sync_timer()
        self.update()

    def clear(self):
        self.model.clear()
        self._sync_timer()
        self.update()

    def _sync_timer(self):
        state = self.model.state
        if self.isVisible() and state is not None and state.running:
            self.timer.start()
        else:
            self.timer.stop()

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
        running = state is not None and state.running
        painter.setFont(self._font(12, bold=True))
        painter.setPen(QColor("#edf5fc"))
        painter.drawText(QRectF(22, 15, width - 44, 24), Qt.AlignmentFlag.AlignLeft, "Pattern preview / scrolling history")
        painter.setFont(self._font(8))
        painter.setPen(QColor("#8fa5bb"))
        painter.drawText(QRectF(22, 42, width - 44, 18), Qt.AlignmentFlag.AlignLeft,
                         "Derived timing / hardware phase is not synchronized")
        status = "RUNNING" if running else "STOPPED" if state else "NO STATE"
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
        elapsed = frame.time_ms
        window_start = elapsed - HISTORY_WINDOW_MS
        mask = frame.mask

        def x_at(time_ms):
            return left + (time_ms - window_start) / HISTORY_WINDOW_MS * plot_width

        # Empty lanes stay empty until time has actually elapsed.
        painter.setPen(Qt.PenStyle.NoPen)
        for row in range(4):
            if row % 2 == 0:
                painter.setBrush(QColor("#162a3d"))
                painter.drawRoundedRect(QRectF(left - 7, top + row * row_height,
                                               plot_width + 14, row_height), 5, 5)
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
                painter.drawText(QRectF(x + 5, top - 23, 150, 15),
                                 Qt.AlignmentFlag.AlignLeft, marker.label)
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
            painter.drawText(QRectF(37, mid + 3, 45, 16), Qt.AlignmentFlag.AlignLeft, "ON" if on else "OFF")

            path = QPainterPath()
            started = False
            for start_ms, end_ms, sample_mask in segments:
                x1, x2 = max(left, x_at(start_ms)), min(right, x_at(end_ms))
                y = high if sample_mask & (1 << row) else low
                if not started:
                    path.moveTo(x1, y)
                    started = True
                else:
                    path.lineTo(x1, y)
                path.lineTo(x2, y)
                if y == high:
                    fill = QColor(color)
                    fill.setAlpha(20 if running else 8)
                    painter.fillRect(QRectF(x1, high, max(0, x2 - x1), low - high), fill)
            # Include a transition received exactly at NOW, without inventing
            # any segment to its right.
            if started:
                path.lineTo(right, high if mask & (1 << row) else low)
            trace = QColor(color)
            trace.setAlpha(245 if running else 115)
            painter.setPen(QPen(trace, 2.1, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            if state is not None:
                point = QPointF(right, high if on else low)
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
            painter.drawText(QRectF(x - 29, bottom + 12, 58, 18),
                             Qt.AlignmentFlag.AlignCenter, label)
        painter.setFont(self._font(7.5))
        painter.setPen(QColor("#6f879e"))
        painter.drawText(QRectF(22, height - 23, width - 44, 16), Qt.AlignmentFlag.AlignLeft,
                         "AGE (ms)   /   HIGH = ON")
        if state is not None:
            cycle_ms = len(pattern_steps(state.mode)) * state.interval_ms
            painter.setFont(self._font(7.5, mono=True))
            painter.setPen(QColor("#9eb1c4"))
            text = f"8s history   |   {cycle_ms / 1000:.2f}s / cycle"
            painter.drawText(QRectF(200, height - 23, width - 223, 16),
                             Qt.AlignmentFlag.AlignRight, text)
