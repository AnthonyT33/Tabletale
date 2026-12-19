"""The row painter of the encyclopedia's entries and page lines lists: wraps each row itself so its last word is never elided."""
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from app.theme import COLOURS, LIST_ITEM_PADDING, RADII, row_text_colour
from app.theme_qt import colour

ALIGNMENT_ROLE = Qt.ItemDataRole.UserRole
KIND_ROLE = Qt.ItemDataRole.UserRole + 1


def wrap_row(text, font, width):
    """The lines of a row wrapped at spaces to fit width; a word wider than width breaks inside the word."""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    spans = []
    while (line := layout.createLine()).isValid():
        line.setLineWidth(max(width, 1))
        spans.append((line.textStart(), line.textLength()))
    layout.endLayout()
    lines = [text[start:start + length] for start, length in spans]
    last = len(lines) - 1
    lines = [line[:-1] if line.endswith(" ") and i < last else line for i, line in enumerate(lines)]
    return tuple(lines) or ("",)


def _line_step(font):
    return math.ceil(QFontMetricsF(font).lineSpacing())


class EntriesDelegate(QStyledItemDelegate):
    def __init__(self, list_widget):
        super().__init__(list_widget)
        self._list = list_widget

    def _text_width(self):
        return max(self._list.viewport().width() - 2 * LIST_ITEM_PADDING[1], 1)

    def _layout(self, option, index):
        styled = type(option)(option)
        self.initStyleOption(styled, index)
        return styled, wrap_row(styled.text, styled.font, self._text_width())

    def sizeHint(self, option, index):
        styled, lines = self._layout(option, index)
        height = len(lines) * _line_step(styled.font) + 2 * LIST_ITEM_PADDING[0]
        return QSize(self._list.viewport().width(), height)

    def paint(self, painter, option, index):
        styled, lines = self._layout(option, index)
        selected = bool(styled.state & QStyle.StateFlag.State_Selected)
        hovered = bool(styled.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        painter.setClipRect(styled.rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = "teal_deep" if selected else "control" if hovered else None
        if fill:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour(COLOURS[fill]))
            painter.drawRoundedRect(QRectF(styled.rect), RADII["xs"], RADII["xs"])
        alignment = index.data(ALIGNMENT_ROLE) or ""
        kind = index.data(KIND_ROLE) or ""
        painter.setPen(colour(row_text_colour(alignment, selected, hovered, kind)))
        painter.setFont(styled.font)
        metrics = QFontMetricsF(styled.font)
        step = _line_step(styled.font)
        top = styled.rect.top() + LIST_ITEM_PADDING[0]
        for i, line in enumerate(lines):
            baseline = top + i * step + (step - metrics.height()) / 2 + metrics.ascent()
            painter.drawText(QPointF(styled.rect.left() + LIST_ITEM_PADDING[1], baseline), line)
        painter.restore()
