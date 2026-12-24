"""The Campaign part of the window: a thin PySide6 view over EncyclopediaViewModel."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from app.encyclopedia_delegate import ALIGNMENT_ROLE, EntriesDelegate
from app.encyclopedia_tabs import TABS
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import set_role, set_spacing


def make_label(role=None, wrap=True):
    """A label that shows its text as written: store text must never be read as rich text."""
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    if role is not None:
        set_role(label, role)
    return label


def make_list(delegate=EntriesDelegate):
    """A list drawn by its own row painter, which wraps rows to its width instead of scrolling sideways."""
    widget = QListWidget()
    widget.setItemDelegate(delegate(widget))
    widget.setWordWrap(True)
    widget.setUniformItemSizes(False)
    widget.setTextElideMode(Qt.TextElideMode.ElideNone)
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    return widget


class EncyclopediaPanel(QWidget):
    review_requested = Signal()
    backgrounds_requested = Signal()
    facts_requested = Signal()
    details_requested = Signal()
    add_entry_requested = Signal()
    rename_requested = Signal()

    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self._shown = {}
        self.message = make_label("empty")
        self.search = QLineEdit()
        self.search.setPlaceholderText(MESSAGES["encyclopedia_search"])
        self.search.textChanged.connect(self._search)
        self.new = QPushButton(MESSAGES["encyclopedia_new_button"])
        self.new.clicked.connect(self._open_new)
        self.chips = QButtonGroup(self)
        tabs = self._build_tabs()
        self.entries = make_list()
        self.entries.itemClicked.connect(lambda item: self._open(self.entries.row(item)))
        self.entries_empty = make_label("empty")
        header = self._build_header()
        self.lines = make_list()
        self.lines.itemClicked.connect(lambda item: self._follow(self.lines.row(item)))
        self.page_empty = make_label("empty")

        left = QVBoxLayout()
        set_spacing(left, gap="sm")
        left.addWidget(self.new)
        left.addLayout(tabs)
        left.addWidget(self.entries_empty)
        left.addWidget(self.entries, 1)
        right = QVBoxLayout()
        right.addLayout(header)
        right.addWidget(self.page_empty)
        right.addWidget(self.lines, 1)
        body = QHBoxLayout()
        set_spacing(body, gap="lg")
        body.addLayout(left, 1)
        body.addLayout(right, 2)
        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.addLayout(body, 1)
        layout = QVBoxLayout(self)
        set_spacing(layout, "lg", "md")
        layout.addWidget(self.message)
        layout.addLayout(self._build_search_row())
        layout.addWidget(self.content, 1)
        layout.addStretch(0)
        self._chain_focus()
        self.refresh()

    def _build_header(self):
        """Back and the page's title, with the open entry's buttons in a row under them."""
        self.back = QPushButton(MESSAGES["encyclopedia_back"])
        self.back.clicked.connect(self._back)
        self.back.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.page_title = make_label("heading")
        policy = self.page_title.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)  # a long word must not push the columns
        self.page_title.setSizePolicy(policy)
        self.edit_details = QPushButton(MESSAGES["memory_edit_details_button"])
        self.edit_details.clicked.connect(lambda _=False: self.details_requested.emit())
        self.edit_details.setToolTip(MESSAGES["memory_edit_details_tip"])
        self.edit_details.setAccessibleDescription(MESSAGES["memory_edit_details_tip"])
        self.edit_facts = QPushButton(MESSAGES["memory_edit_facts_button"])
        self.edit_facts.clicked.connect(lambda _=False: self.facts_requested.emit())
        self.rename_entry = QPushButton(MESSAGES["memory_edit_rename_button"])
        self.rename_entry.clicked.connect(lambda _=False: self.rename_requested.emit())
        self.rename_entry.setToolTip(MESSAGES["memory_edit_rename_tip"])
        self.rename_entry.setAccessibleDescription(MESSAGES["memory_edit_rename_tip"])
        for made in (self.edit_details, self.edit_facts, self.rename_entry):
            made.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        title_row, buttons = QHBoxLayout(), QHBoxLayout()
        for row in (title_row, buttons):
            row.setContentsMargins(0, 0, 0, 0)
            set_spacing(row, gap="sm")
        title_row.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        title_row.addWidget(self.page_title, 1)
        buttons.addWidget(self.edit_details)
        buttons.addWidget(self.edit_facts)
        buttons.addStretch(1)
        buttons.addWidget(self.rename_entry)
        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        set_spacing(header, gap="sm")
        header.addLayout(title_row)
        header.addLayout(buttons)
        return header

    def _build_search_row(self):
        """The search box, then the page-wide buttons at its end, where they add no height.

        It sits outside the content, so Add an entry… and Backgrounds… can stand under an empty page's message.
        """
        self.add_entry = QPushButton(MESSAGES["memory_edit_entry_button"])
        self.add_entry.clicked.connect(lambda _=False: self.add_entry_requested.emit())
        self.backgrounds = QPushButton(MESSAGES["memory_edit_backgrounds_button"])
        self.backgrounds.clicked.connect(lambda _=False: self.backgrounds_requested.emit())
        self.review = QPushButton(MESSAGES["memory_review_button"])
        self.review.clicked.connect(lambda _=False: self.review_requested.emit())
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(self.search, 1)
        row.addWidget(self.add_entry)
        row.addWidget(self.backgrounds)
        row.addWidget(self.review)
        row.addStretch(0)
        return row

    def _chain_focus(self):
        chain = (self.search, self.add_entry, self.backgrounds, self.review, self.new, *self.chips.buttons(), self.entries,
                 self.back, self.edit_details, self.edit_facts, self.rename_entry, self.lines)
        for before, after in zip(chain, chain[1:]):
            self.setTabOrder(before, after)

    def _build_tabs(self):
        """The category chips: a fixed grid of two columns, so a changing count never moves anything."""
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        set_spacing(grid, gap="sm")
        grid.setVerticalSpacing(SPACING["xs"])
        for column in (0, 1):
            grid.setColumnStretch(column, 1)
        self.chips.setExclusive(True)
        for i in range(len(TABS)):
            chip = QPushButton()
            chip.setCheckable(True)
            chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            set_role(chip, "chip")
            self.chips.addButton(chip, i)
            grid.addWidget(chip, i // 2, i % 2)
        self.chips.idClicked.connect(self._choose_tab)
        return grid

    def refresh(self):
        """Show the view-model's current state."""
        state = self.vm.state()
        self.message.setText(state.message)
        self.message.setVisible(bool(state.message))
        self.content.setVisible(not state.message)
        self.search.setVisible(not state.message)
        if self.search.text() != state.query:
            self.search.blockSignals(True)
            self.search.setText(state.query)
            self.search.blockSignals(False)
        self.search.setEnabled(state.search_enabled)
        self._fill(self.entries, (state.entries, state.entry_links, state.entry_alignments), bold_plain=True, to_top=True)
        self._fill(self.lines, (state.lines, state.line_links, state.line_alignments), bold_plain=False, to_top=True)
        for label, text in ((self.entries_empty, state.entries_empty), (self.page_empty, state.page_empty),
                            (self.page_title, state.title)):
            label.setText(text)
            label.setVisible(bool(text))
        self.back.setEnabled(state.back_enabled)
        self.new.setEnabled(state.new_enabled)
        self.review.setVisible(state.review_enabled)
        self.add_entry.setVisible(state.add_entry_enabled)
        self.backgrounds.setVisible(state.backgrounds_enabled)
        self.edit_details.setVisible(state.details_enabled)
        self.edit_facts.setVisible(state.facts_enabled)
        self.rename_entry.setVisible(state.rename_enabled)
        self._show_tabs(state)
        self._select(state.selected)

    def _show_tabs(self, state):
        for chip in self.chips.buttons():
            index = self.chips.id(chip)
            chip.setText(state.tabs[index] if state.tabs else "")
            chip.setChecked(index == state.tab)
            dimmed = bool(state.tab_dimmed[index]) if state.tab_dimmed else False
            if chip.property("dimmed") != dimmed:
                chip.setProperty("dimmed", dimmed)
                chip.style().unpolish(chip)
                chip.style().polish(chip)

    def _select(self, row):
        """Make the open page's row the list's current one and bring it into view, without opening anything."""
        if row < 0:
            self.entries.setCurrentRow(-1)
            self.entries.clearSelection()
            return
        self.entries.setCurrentRow(row)
        self.entries.scrollToItem(self.entries.item(row), QAbstractItemView.ScrollHint.EnsureVisible)

    def _fill(self, widget, rows, bold_plain, to_top=False):
        """Rebuild a list only when its rows changed; link rows are underlined, the others bold if asked.

        With to_top the rebuilt list is scrolled back to its first row."""
        if self._shown.get(widget) == rows:
            return
        self._shown[widget] = rows
        widget.clear()
        for text, link, alignment in zip(*rows):
            item = QListWidgetItem(text)
            item.setData(ALIGNMENT_ROLE, alignment)
            font = item.font()
            font.setUnderline(link)
            font.setBold(bold_plain and not link)
            item.setFont(font)
            widget.addItem(item)
        if to_top:
            widget.verticalScrollBar().setValue(0)

    def _search(self, text):
        self.vm.set_query(text)
        self.refresh()

    def _open(self, row):
        self.vm.open_entry(row)
        self.refresh()

    def _follow(self, row):
        self.vm.follow(row)
        self.refresh()

    def _choose_tab(self, index):
        self.vm.set_tab(index)
        self.refresh()

    def _open_new(self):
        self.vm.open_new()
        self.refresh()

    def _back(self):
        self.vm.back()
        self.refresh()
