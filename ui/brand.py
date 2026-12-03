"""Draw the Shelby trace-S mark.

The title tile, log watermark and application icon all come from this module."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QImage, QPainter, QPainterPath, QPen, QPixmap,
)

MARK_COLOR = "#FFFFFF"
TILE_COLOR = "#050505"

# Outline in a 100-unit design grid: 14-unit stroke, chiselled free ends.
_OUTLINE = (
    (22.0, 18.0), (70.0, 18.0), (78.0, 26.0), (78.0, 32.0),
    (36.0, 32.0), (36.0, 36.0), (78.0, 36.0), (78.0, 82.0),
    (30.0, 82.0), (22.0, 74.0), (22.0, 68.0), (64.0, 68.0),
    (64.0, 50.0), (22.0, 50.0), (22.0, 32.0),
)
_DESIGN_W = 56.0
_DESIGN_H = 64.0


def _trace(rect: QRectF) -> QPainterPath:
    scale = min(rect.width() / _DESIGN_W, rect.height() / _DESIGN_H)
    ox = rect.left() + (rect.width() - _DESIGN_W * scale) / 2
    oy = rect.top() + (rect.height() - _DESIGN_H * scale) / 2
    path = QPainterPath()
    for index, (px, py) in enumerate(_OUTLINE):
        point = QPointF(ox + (px - 22.0) * scale, oy + (py - 18.0) * scale)
        if index == 0:
            path.moveTo(point)
        else:
            path.lineTo(point)
    path.closeSubpath()
    return path


def mark_image(size: int, color: str = MARK_COLOR,
               inset: float = 0.165) -> QImage:
    """Transparent square containing the mark in one flat colour."""
    size = max(8, int(size))
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    box = QRectF(size * inset, size * inset,
                 size * (1 - inset * 2), size * (1 - inset * 2))
    painter.drawPath(_trace(box))
    painter.end()
    return image


def mark_pixmap(size: int = 40, color: str = MARK_COLOR) -> QPixmap:
    return QPixmap.fromImage(mark_image(size, color))


def tile_image(size: int, color: str = MARK_COLOR,
               background: str = TILE_COLOR) -> QImage:
    """Application icon: a chamfered black plate carrying the white mark."""
    size = max(16, int(size))
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)

    pad = size * 0.035
    plate = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    cut = size * 0.16
    path = QPainterPath()
    path.moveTo(plate.left() + cut, plate.top())
    path.lineTo(plate.right(), plate.top())
    path.lineTo(plate.right(), plate.bottom() - cut)
    path.lineTo(plate.right() - cut, plate.bottom())
    path.lineTo(plate.left(), plate.bottom())
    path.lineTo(plate.left(), plate.top() + cut)
    path.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(background))
    painter.drawPath(path)

    edge = QPen(QColor("#4A4A4A"), max(1.0, size * 0.012))
    painter.setPen(edge)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.end()

    mark = mark_image(size, color, inset=0.29)
    composed = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    composed.fill(Qt.transparent)
    painter = QPainter(composed)
    painter.drawImage(0, 0, image)
    painter.drawImage(0, 0, mark)
    painter.end()
    return composed


def tile_pixmap(size: int = 64) -> QPixmap:
    return QPixmap.fromImage(tile_image(size))
