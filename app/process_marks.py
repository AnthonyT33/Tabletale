"""The painted status marks shown before each session in the Process tab's picker."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF

from app.theme import COLOURS, MARK_COLOUR_DISABLED, MARK_COLOUR_HIGHLIGHTED, MARK_COLOURS
from app.theme_qt import colour

LOGICAL = 16
SCALES = (1, 1.25, 1.5, 2)
RING = QRectF(2.5, 2.5, 11, 11)
DISC = QRectF(1.5, 1.5, 13, 13)
TICK = QPolygonF([QPointF(4.75, 8.25), QPointF(7, 10.5), QPointF(11.25, 5.75)])
HALF_TURN, THREE_QUARTER_TURN = 180 * 16, 270 * 16
TOP = 90 * 16


def _paint(status, ink, scale):
    side = round(LOGICAL * scale)
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(ink, 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if status == "done":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(DISC)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(TICK)
    elif status == "unended":
        painter.setPen(pen)
        painter.drawArc(RING, TOP, THREE_QUARTER_TURN)
    else:
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(RING)
        if status == "partial":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
            painter.drawPie(RING, TOP, HALF_TURN)
    painter.end()
    return QPixmap.fromImage(image)


def mark_icons():
    """One icon per session status, with a pixmap for each device pixel ratio and each icon mode."""
    highlighted = colour(COLOURS[MARK_COLOUR_HIGHLIGHTED])
    disabled = colour(COLOURS[MARK_COLOUR_DISABLED])
    icons = {}
    for status, token in MARK_COLOURS.items():
        icon = QIcon()
        modes = ((QIcon.Mode.Normal, colour(COLOURS[token])), (QIcon.Mode.Selected, highlighted),
                 (QIcon.Mode.Active, highlighted), (QIcon.Mode.Disabled, disabled))
        for mode, ink in modes:
            for scale in SCALES:
                icon.addPixmap(_paint(status, ink, scale), mode)
        icons[status] = icon
    return icons
