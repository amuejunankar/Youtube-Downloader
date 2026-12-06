"""Small vector icons painted at runtime, so the UI needs no image assets."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _pen(color: QColor, width: float) -> QPen:
    pen = QPen(color)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor, width: float = 1.7) -> None:
    """Draw a line icon named ``name`` inside ``rect``."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(_pen(color, width))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = x + w / 2, y + h / 2
    path = QPainterPath()

    if name == "home":
        path.moveTo(x + w * 0.14, y + h * 0.46)
        path.lineTo(cx, y + h * 0.16)
        path.lineTo(x + w * 0.86, y + h * 0.46)
        painter.drawPath(path)
        painter.drawPolyline(
            [QPointF(x + w * 0.24, y + h * 0.44), QPointF(x + w * 0.24, y + h * 0.84),
             QPointF(x + w * 0.76, y + h * 0.84), QPointF(x + w * 0.76, y + h * 0.44)]
        )
    elif name == "download":
        painter.drawLine(QPointF(cx, y + h * 0.16), QPointF(cx, y + h * 0.62))
        painter.drawPolyline(
            [QPointF(x + w * 0.30, y + h * 0.42), QPointF(cx, y + h * 0.66),
             QPointF(x + w * 0.70, y + h * 0.42)]
        )
        painter.drawPolyline(
            [QPointF(x + w * 0.20, y + h * 0.80), QPointF(x + w * 0.80, y + h * 0.80)]
        )
    elif name == "clock":
        painter.drawEllipse(QRectF(x + w * 0.14, y + h * 0.14, w * 0.72, h * 0.72))
        painter.drawLine(QPointF(cx, y + h * 0.32), QPointF(cx, cy))
        painter.drawLine(QPointF(cx, cy), QPointF(x + w * 0.66, y + h * 0.62))
    elif name == "settings":
        painter.drawEllipse(QRectF(x + w * 0.18, y + h * 0.18, w * 0.64, h * 0.64))
        painter.drawEllipse(QRectF(x + w * 0.38, y + h * 0.38, w * 0.24, h * 0.24))
        import math

        for i in range(8):
            angle = math.radians(i * 45)
            p1 = QPointF(cx + math.cos(angle) * w * 0.34, cy + math.sin(angle) * h * 0.34)
            p2 = QPointF(cx + math.cos(angle) * w * 0.46, cy + math.sin(angle) * h * 0.46)
            painter.drawLine(p1, p2)
    elif name == "info":
        painter.drawEllipse(QRectF(x + w * 0.14, y + h * 0.14, w * 0.72, h * 0.72))
        painter.drawPoint(QPointF(cx, y + h * 0.36))
        painter.drawLine(QPointF(cx, y + h * 0.50), QPointF(cx, y + h * 0.68))
    elif name == "search":
        painter.drawEllipse(QRectF(x + w * 0.16, y + h * 0.16, w * 0.52, h * 0.52))
        painter.drawLine(QPointF(x + w * 0.64, y + h * 0.64), QPointF(x + w * 0.84, y + h * 0.84))
    elif name == "folder":
        path.moveTo(x + w * 0.14, y + h * 0.30)
        path.lineTo(x + w * 0.42, y + h * 0.30)
        path.lineTo(x + w * 0.50, y + h * 0.42)
        path.lineTo(x + w * 0.86, y + h * 0.42)
        path.lineTo(x + w * 0.86, y + h * 0.78)
        path.lineTo(x + w * 0.14, y + h * 0.78)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "play":
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(
            [
                QPointF(x + w * 0.30, y + h * 0.20),
                QPointF(x + w * 0.30, y + h * 0.80),
                QPointF(x + w * 0.82, cy),
            ]
        )
    elif name == "pause":
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(x + w * 0.28, y + h * 0.22, w * 0.14, h * 0.56), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(x + w * 0.58, y + h * 0.22, w * 0.14, h * 0.56), 1.5, 1.5)
    elif name == "close":
        painter.drawLine(QPointF(x + w * 0.28, y + h * 0.28), QPointF(x + w * 0.72, y + h * 0.72))
        painter.drawLine(QPointF(x + w * 0.72, y + h * 0.28), QPointF(x + w * 0.28, y + h * 0.72))
    elif name == "trash":
        painter.drawLine(QPointF(x + w * 0.20, y + h * 0.30), QPointF(x + w * 0.80, y + h * 0.30))
        painter.drawLine(QPointF(x + w * 0.40, y + h * 0.20), QPointF(x + w * 0.60, y + h * 0.20))
        painter.drawPolyline(
            [QPointF(x + w * 0.28, y + h * 0.32), QPointF(x + w * 0.33, y + h * 0.82),
             QPointF(x + w * 0.67, y + h * 0.82), QPointF(x + w * 0.72, y + h * 0.32)]
        )
    elif name == "sun":
        painter.drawEllipse(QRectF(x + w * 0.34, y + h * 0.34, w * 0.32, h * 0.32))
        import math

        for i in range(8):
            angle = math.radians(i * 45)
            p1 = QPointF(cx + math.cos(angle) * w * 0.30, cy + math.sin(angle) * h * 0.30)
            p2 = QPointF(cx + math.cos(angle) * w * 0.44, cy + math.sin(angle) * h * 0.44)
            painter.drawLine(p1, p2)
    elif name == "moon":
        path.addEllipse(QRectF(x + w * 0.18, y + h * 0.16, w * 0.64, h * 0.64))
        cut = QPainterPath()
        cut.addEllipse(QRectF(x + w * 0.36, y + h * 0.06, w * 0.60, h * 0.60))
        painter.drawPath(path.subtracted(cut))
    elif name == "link":
        painter.drawRoundedRect(QRectF(x + w * 0.10, y + h * 0.38, w * 0.46, h * 0.26), h * 0.13, h * 0.13)
        painter.drawRoundedRect(QRectF(x + w * 0.44, y + h * 0.38, w * 0.46, h * 0.26), h * 0.13, h * 0.13)
    elif name == "check":
        painter.drawPolyline(
            [QPointF(x + w * 0.22, y + h * 0.52), QPointF(x + w * 0.42, y + h * 0.72),
             QPointF(x + w * 0.78, y + h * 0.28)]
        )
    elif name == "refresh":
        path.addEllipse(QRectF(x + w * 0.20, y + h * 0.20, w * 0.60, h * 0.60))
        painter.drawPath(path)
        painter.drawPolyline(
            [QPointF(x + w * 0.58, y + h * 0.14), QPointF(x + w * 0.80, y + h * 0.20),
             QPointF(x + w * 0.74, y + h * 0.40)]
        )
    else:  # a dot as a fallback
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - 1, cy - 1, 2, 2))

    painter.restore()


def icon(name: str, color: str, size: int = 20, width: float = 1.7) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_icon(p, name, QRectF(0, 0, size, size), QColor(color), width)
    p.end()
    return QIcon(pm)
