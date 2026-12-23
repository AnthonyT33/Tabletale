"""The Home part of the window: a thin PySide6 view over HomeViewModel, with its own row painter."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidgetItem, QStyle, QVBoxLayout, QWidget

from app.encyclopedia_delegate import ALIGNMENT_ROLE, KIND_ROLE, EntriesDelegate
from app.encyclopedia_panel import make_label, make_list
from app.theme import SPACING, TYPE, resolve_fonts
from app.theme_qt import make_card, set_spacing

COLUMN_MAX_WIDTH = 800
_INERT = QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected


class HomeDelegate(EntriesDelegate):
    """The entries painter without hover or selection, with extra space above headings and notes after the first row."""

    @staticmethod
    def _space_above(index):
        return SPACING["sm"] if index.row() > 0 and index.data(KIND_ROLE) in ("heading", "note") else 0

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(size.height() + self._space_above(index))
        return size

    def paint(self, painter, option, index):
        inert = type(option)(option)
        inert.state &= ~_INERT
        inert.rect = inert.rect.adjusted(0, self._space_above(index), 0, 0)
        super().paint(painter, inert, index)


class HomePanel(QWidget):
    def __init__(self, vm, footer=None):
        """`footer` is a row about the app (with a `button`), kept at the bottom of the page under the card."""
        super().__init__()
        self.vm = vm
        self.message = make_label("empty")
        self.title = make_label("title")
        self.lines = make_list(HomeDelegate)
        self.lines.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.lines.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.card, card_layout = make_card()
        set_spacing(card_layout, gap="sm")
        card_layout.addWidget(self.title)
        card_layout.addWidget(self.lines, 1)

        column = QWidget()
        column.setMaximumWidth(COLUMN_MAX_WIDTH)
        stack = QVBoxLayout(column)
        stack.setContentsMargins(0, 0, 0, 0)
        set_spacing(stack, gap="md")
        stack.addWidget(self.message, 1, Qt.AlignmentFlag.AlignTop)
        stack.addWidget(self.card, 1)
        if footer is not None:
            stack.addWidget(footer)
            self.setTabOrder(self.lines, footer.button)
        row = QHBoxLayout(self)
        set_spacing(row, ("md", "sm"))
        row.addStretch(1)
        row.addWidget(column, 100)
        row.addStretch(1)
        self.refresh()

    def refresh(self):
        """Show the view-model's current state."""
        state = self.vm.state()
        self.message.setText(state.message)
        self.message.setVisible(bool(state.message))
        self.card.setVisible(not state.message)
        self.title.setText(state.title)
        heading_family = resolve_fonts(QFontDatabase.families())["heading"]
        self.lines.clear()
        for text, alignment, kind in zip(state.lines, state.line_alignments, state.line_kinds):
            item = QListWidgetItem(text)
            item.setData(ALIGNMENT_ROLE, alignment)
            item.setData(KIND_ROLE, kind)
            if kind == "heading":
                font = item.font()
                if heading_family:
                    font.setFamily(heading_family)
                font.setPointSize(TYPE["subheading"][1])
                font.setBold(True)
                item.setFont(font)
            self.lines.addItem(item)
        self.lines.verticalScrollBar().setValue(0)
