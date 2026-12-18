"""Theme-aware AI charts drawn from measured signals and model results."""

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QWidget


def muted(widget, alpha=40):
    color = QColor(widget.palette().color(QPalette.ColorRole.WindowText))
    color.setAlpha(alpha)
    return color


class LearningChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.series = []
        self.caption = "No results yet"
        self.setMinimumHeight(210)
        self.setMinimumWidth(210)
        self.setMouseTracking(True)
        self._plot = None
        self._bounds = None
        self._hover_x = None

    def set_series(self, series, caption=""):
        self.series, self.caption = series, caption
        self.update()

    def mouseMoveEvent(self, event):
        if self._plot is not None and self._bounds and self._plot.contains(event.position()):
            xmin, xmax, _, _ = self._bounds
            self._hover_x = xmin + (
                event.position().x() - self._plot.left()
            ) / self._plot.width() * (xmax - xmin)
            lines = []
            for label, _, points in self.series:
                if points:
                    x, y = min(points, key=lambda p: abs(p[0] - self._hover_x))
                    lines.append(f"{label}: {y:.4g}  (x={x:.1f})")
            self.setToolTip("\n".join(lines))
        else:
            self._hover_x = None
        self.update()

    def leaveEvent(self, event):
        self._hover_x = None
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        rect = QRectF(54, 32, max(1, self.width() - 72), max(1, self.height() - 90))
        self._plot = rect
        painter.setPen(text)
        painter.drawText(
            QRectF(6, 2, self.width() - 12, 25), Qt.AlignmentFlag.AlignLeft, self.caption
        )
        values = [(x, y) for _, _, points in self.series for x, y in points]
        if not values:
            self._bounds = None
            painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Waiting for data")
            return
        xmin, xmax = min(x for x, _ in values), max(x for x, _ in values)
        ymin, ymax = min(y for _, y in values), max(y for _, y in values)
        if xmin == xmax:
            xmax = xmin + 1
        pad = max(abs(ymax) * 0.03, (ymax - ymin) * 0.1, 1e-6)
        ymin, ymax = ymin - pad, ymax + pad
        self._bounds = xmin, xmax, ymin, ymax
        for i in range(4):
            y = rect.top() + rect.height() * i / 3
            painter.setPen(QPen(muted(self), 1, Qt.PenStyle.DotLine))
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
            value = ymax - (ymax - ymin) * i / 3
            painter.setPen(text)
            painter.drawText(QRectF(0, y - 9, 47, 20), Qt.AlignmentFlag.AlignRight, f"{value:.3g}")
        painter.drawText(QRectF(rect.left(), rect.bottom() + 6, 85, 20), f"{xmin:.0f}")
        painter.drawText(
            QRectF(rect.right() - 85, rect.bottom() + 6, 85, 20),
            Qt.AlignmentFlag.AlignRight,
            f"{xmax:.0f}",
        )
        for _, color, points in self.series:
            path = QPainterPath()
            for index, (x, y) in enumerate(points):
                px = rect.left() + (x - xmin) / (xmax - xmin) * rect.width()
                py = rect.bottom() - (y - ymin) / (ymax - ymin) * rect.height()
                path.lineTo(px, py) if index else path.moveTo(px, py)
            painter.setPen(QPen(QColor(color), 2.5))
            painter.drawPath(path)
        if self._hover_x is not None and xmin <= self._hover_x <= xmax:
            x = rect.left() + (self._hover_x - xmin) / (xmax - xmin) * rect.width()
            painter.setPen(QPen(muted(self, 110), 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(x), int(rect.top()), int(x), int(rect.bottom()))
        painter.setPen(text)
        painter.drawText(
            QRectF(rect.left(), rect.bottom() + 29, rect.width(), 20),
            Qt.AlignmentFlag.AlignCenter,
            "    ".join(label for label, _, _ in self.series),
        )


class ModelDiagram(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(125)
        self.setAccessibleName("Autoencoder architecture: 90, 32, 8, 32, 90")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        nodes = (
            ("Input", "90"),
            ("Encode", "32"),
            ("Bottleneck", "8"),
            ("Decode", "32"),
            ("Output", "90"),
        )
        gap = 18
        width = max(1, (self.width() - 8 - gap * 4) / 5)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        for i, (title, value) in enumerate(nodes):
            rect = QRectF(4 + i * (width + gap), 16, width, 76)
            if i:
                painter.setPen(QPen(muted(self, 110), 2))
                x = rect.left() - gap
                painter.drawLine(int(x + 3), 54, int(rect.left() - 3), 54)
            fill = QColor(accent if i == 2 else self.palette().color(QPalette.ColorRole.Window))
            if i == 2:
                fill.setAlpha(80)
            painter.setBrush(fill)
            painter.setPen(QPen(accent if i == 2 else muted(self), 1))
            painter.drawRoundedRect(rect, 10, 10)
            painter.setPen(text)
            font = QFont(self.font())
            font.setPointSize(8)
            painter.setFont(font)
            painter.drawText(
                QRectF(rect.left() + 2, 24, width - 4, 20), Qt.AlignmentFlag.AlignCenter, title
            )
            font.setPointSize(18)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                QRectF(rect.left(), 48, width, 30), Qt.AlignmentFlag.AlignCenter, value
            )
        painter.setFont(self.font())
        painter.setPen(text)
        painter.drawText(
            QRectF(0, 100, self.width(), 22),
            Qt.AlignmentFlag.AlignCenter,
            "30 x 3 measurements  \u2192  8-value code  \u2192  30 x 3 output",
        )


class ScoreDial(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ratio = None
        self.setFixedSize(120, 112)
        self.setAccessibleName("Reconstruction error relative to the learned threshold")

    def set_ratio(self, ratio):
        self.ratio = ratio
        self.setAccessibleDescription(
            "No current score" if ratio is None else f"{ratio:.2f} times the threshold"
        )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(0.8, 0.8)
        rect = QRectF(15, 8, 120, 120)
        painter.setPen(QPen(muted(self), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 225 * 16, -270 * 16)
        if self.ratio is not None:
            color = (
                QColor("#df9644")
                if self.ratio > 1
                else self.palette().color(QPalette.ColorRole.Highlight)
            )
            painter.setPen(QPen(color, 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(rect, 225 * 16, -int(min(2, max(0, self.ratio)) / 2 * 270 * 16))
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        font = QFont(self.font())
        font.setPointSize(20)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(12, 43, 126, 38),
            Qt.AlignmentFlag.AlignCenter,
            "--" if self.ratio is None else f"{self.ratio:.2f}x",
        )
        painter.setFont(self.font())
        painter.drawText(QRectF(12, 80, 126, 22), Qt.AlignmentFlag.AlignCenter, "score / threshold")


class ErrorHistogram(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values, self.threshold = [], None
        self.setMinimumHeight(200)
        self.setAccessibleName("Held-out normal-window reconstruction errors")

    def set_errors(self, values, threshold):
        self.values = [float(v) for v in values if math.isfinite(v) and v >= 0]
        self.threshold = threshold
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        rect = QRectF(40, 30, max(1, self.width() - 60), max(1, self.height() - 94))
        painter.setPen(text)
        if not self.values or self.threshold is None:
            painter.drawText(
                rect, Qt.AlignmentFlag.AlignCenter, "Train a model to see test-window errors"
            )
            return
        maximum = max(max(self.values), self.threshold, 1e-9) * 1.08
        normal, flagged = [0] * 24, [0] * 24
        for value in self.values:
            index = min(23, int(value / maximum * 24))
            (flagged if value > self.threshold else normal)[index] += 1
        peak = max(a + b for a, b in zip(normal, flagged))
        painter.setPen(QPen(muted(self), 1))
        for i in range(3):
            y = rect.bottom() - rect.height() * i / 2
            painter.setPen(QPen(muted(self), 1))
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
            painter.setPen(text)
            painter.drawText(
                QRectF(0, y - 9, 33, 20), Qt.AlignmentFlag.AlignRight, f"{peak * i / 2:.0f}"
            )
        painter.setPen(Qt.PenStyle.NoPen)
        for i, (a, b) in enumerate(zip(normal, flagged)):
            x, width = rect.left() + i * rect.width() / 24, max(1, rect.width() / 24 - 2)
            for count, bottom, color in (
                (a, rect.bottom(), "#2aaca4"),
                (b, rect.bottom() - a / peak * rect.height(), "#df9644"),
            ):
                height = count / peak * rect.height()
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(QRectF(x, bottom - height, width, height), 2, 2)
        threshold_x = rect.left() + self.threshold / maximum * rect.width()
        painter.setPen(QPen(QColor("#df9644"), 2, Qt.PenStyle.DashLine))
        painter.drawLine(int(threshold_x), int(rect.top()), int(threshold_x), int(rect.bottom()))
        painter.setPen(text)
        painter.drawText(
            QRectF(rect.left(), 2, rect.width(), 22), "Normal windows: teal   |   Flagged: amber"
        )
        painter.drawText(QRectF(rect.left(), rect.bottom() + 2, 50, 22), "0")
        painter.drawText(
            QRectF(rect.right() - 70, rect.bottom() + 2, 70, 22),
            Qt.AlignmentFlag.AlignRight,
            f"{maximum:.3g}",
        )
        painter.drawText(
            QRectF(rect.left(), rect.bottom() + 25, rect.width(), 22),
            Qt.AlignmentFlag.AlignCenter,
            f"Reconstruction error   |   Threshold {self.threshold:.3g}",
        )
