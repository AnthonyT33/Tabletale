"""The Character backgrounds dialog: a thin PySide6 view over BackgroundsViewModel."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.encyclopedia_panel import make_list
from app.memory_edit_widgets import (EditDialog, chain_focus, enable, length_line, lines_high, set_box_text,
                                     show_length, show_rows, text_box)
from app.memory_review_widgets import button, column, label, waiting
from app.messages import MESSAGES
from app.notes_widgets import ElidedLabel
from app.theme import SPACING
from app.theme_qt import set_spacing
from core.memory_edit import clean_background


class _BuddyName(ElidedLabel):
    """A name that labels a box: Qt would eat a single "&" in it as a shortcut mark."""

    def _elide(self):
        super()._elide()
        QLabel.setText(self, self.text().replace("&", "&&"))


class BackgroundsDialog(EditDialog):
    def __init__(self, vm, parent=None):
        super().__init__(vm, "backgrounds", parent)

    def _build(self, body):
        self.intro = label("memory_edit_backgrounds_intro")
        self.players_note = label()
        self.players_note.setProperty("alert", True)
        self.empty = label(role="empty")
        self.names = make_list()
        self.names.setAccessibleName(MESSAGES["encyclopedia_pcs"])
        self.names.currentRowChanged.connect(lambda row: self._act(lambda: self.vm.select(row)))
        self.columns = QWidget()
        columns = QHBoxLayout(self.columns)
        columns.setContentsMargins(0, 0, 0, 0)
        set_spacing(columns, gap="lg")
        columns.addWidget(self.names, 1)
        columns.addLayout(self._build_editor(), 2)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="md")
        for widget in (self.intro, self.players_note, self.empty):
            layout.addWidget(widget)
        layout.addWidget(self.columns, 1)
        layout.addStretch(0)
        self.save_button = button("memory_edit_save", self._save, "primary")
        return (self.save_button,)

    def _build_editor(self):
        self.name = _BuddyName()
        self.unsaved = label("memory_edit_unsaved", "caption")
        self.unsaved.setWordWrap(False)
        self.box = text_box(6)
        self.name.setBuddy(self.box)
        self.box.textChanged.connect(lambda: self._act(lambda: self.vm.edit(self.box.toPlainText())))
        self.length = length_line()
        header = QHBoxLayout()
        set_spacing(header, gap="sm")
        header.addWidget(self.name, 1)
        header.addWidget(self.unsaved)
        editor = QVBoxLayout()
        set_spacing(editor, gap="xs")
        editor.addLayout(header)
        editor.addWidget(self.box, 1)
        editor.addWidget(self.length)
        editor.addWidget(self._build_saved_version())
        return editor

    def _build_saved_version(self):
        self.compare, layout = column(spacing=SPACING["xs"])
        caption = label("memory_edit_saved_version", "caption")
        self.saved_box = text_box(5)
        self.saved_box.setReadOnly(True)
        self.saved_box.setFixedHeight(lines_high(self.saved_box, 5))
        caption.setBuddy(self.saved_box)
        layout.addWidget(caption)
        layout.addWidget(self.saved_box)
        return self.compare

    def _focus_first(self):
        chain_focus(self.names, self.box, self.saved_box, self.save_button, self.close_button)
        (self.names if self._shown.rows else self.close_button).setFocus()

    def _show(self, state, previous, focused):
        listed = bool(state.rows)
        self.intro.setVisible(listed)
        self.columns.setVisible(listed)
        for shown, text in ((self.players_note, state.players_note), (self.empty, state.empty)):
            shown.setText(text)
            shown.setVisible(bool(text))
        self.save_button.setVisible(listed and not state.message)
        show_rows(self.names, state.rows)
        if self.names.currentRow() != state.selected:
            self.names.blockSignals(True)
            self.names.setCurrentRow(state.selected)
            self.names.blockSignals(False)
        self._show_editor(state, previous)
        enable(self.save_button, state.save_enabled, focused, self.box)

    def _show_editor(self, state, previous):
        other = previous is None or (previous.selected, previous.name) != (state.selected, state.name)
        # without a draft the box follows what is stored; typing is never overwritten
        stale = not state.unsaved and clean_background(self.box.toPlainText()) != clean_background(state.text)
        if other or stale:
            set_box_text(self.box, state.text)
        self.name.setText(state.name)
        self.box.setAccessibleName(state.name)
        self.unsaved.setVisible(state.unsaved)
        show_length(self.length, state.length, state.over)
        if state.compare and self.saved_box.toPlainText() != state.saved_version:
            self.saved_box.setPlainText(state.saved_version)
        self.compare.setVisible(state.compare)

    def _save(self):
        self.box.setFocus(Qt.FocusReason.OtherFocusReason)  # Save disables itself once it has saved
        with waiting():
            self.vm.save()
            self._sync()
