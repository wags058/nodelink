"""Small Qt learning curves and actual/reconstructed signal plots."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QWidget


class LearningChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.series = []
        self.caption = "No results yet"
        self.setMinimumHeight(190)
        self.setMinimumWidth(210)

    def set_series(self, series, caption=""):
        self.series, self.caption = series, caption
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        muted = QColor(text)
        muted.setAlpha(35)
        rect = QRectF(54, 30, max(1, self.width() - 68), max(1, self.height() - 84))
        painter.setPen(text)
        painter.drawText(QRectF(5, 2, self.width() - 10, 22), Qt.AlignmentFlag.AlignLeft, self.caption)
        values = [(x, y) for _, _, points in self.series for x, y in points]
        if not values:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Waiting for results")
            return
        xmin, xmax = min(x for x, _ in values), max(x for x, _ in values)
        ymin, ymax = min(y for _, y in values), max(y for _, y in values)
        if xmin == xmax:
            xmax = xmin + 1
        pad = max(abs(ymax) * .05, (ymax - ymin) * .1, 1e-6)
        ymin, ymax = ymin - pad, ymax + pad
        painter.setPen(QPen(muted, 1))
        for i in range(3):
            y = rect.top() + rect.height() * i / 2
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
        painter.setPen(text)
        painter.drawText(QRectF(0, rect.top() - 9, 48, 20), Qt.AlignmentFlag.AlignRight, f"{ymax:.3g}")
        painter.drawText(QRectF(0, rect.bottom() - 10, 48, 20), Qt.AlignmentFlag.AlignRight, f"{ymin:.3g}")
        painter.drawText(QRectF(rect.left(), rect.bottom() + 5, 80, 20), f"{xmin:.0f}")
        painter.drawText(QRectF(rect.right() - 80, rect.bottom() + 5, 80, 20),
                         Qt.AlignmentFlag.AlignRight, f"{xmax:.0f}")
        for label, color, points in self.series:
            path = QPainterPath()
            for index, (x, y) in enumerate(points):
                px = rect.left() + (x - xmin) / (xmax - xmin) * rect.width()
                py = rect.bottom() - (y - ymin) / (ymax - ymin) * rect.height()
                if index:
                    path.lineTo(px, py)
                else:
                    path.moveTo(px, py)
            painter.setPen(QPen(QColor(color), 2))
            painter.drawPath(path)
        legend = "    ".join(label for label, _, _ in self.series)
        painter.setPen(text)
        painter.drawText(QRectF(rect.left(), rect.bottom() + 23, rect.width(), 16),
                         Qt.AlignmentFlag.AlignCenter, legend)
