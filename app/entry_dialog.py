"""The Rename or delete dialog: a thin PySide6 view over EntryViewModel."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QHBoxLayout, QLineEdit, QRadioButton, QVBoxLayout

from app.entry_vm import KIND_KEYS
from app.memory_edit_widgets import (EditDialog, ask_to_delete, chain_focus, enable, length_line, show_length,
                                     wrappable)
from app.memory_review_widgets import button, check_radio, column, label, step_radio, waiting
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import set_spacing

ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)
NOTE_INDENT = 35  # under the check box's text, past its indicator


class EntryDialog(EditDialog):
    def __init__(self, vm, parent=None):
        self.name = None  # QDialog may call setVisible before the body is built
        super().__init__(vm, "entry", parent)

    def _build(self, body):
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="md")
        layout.addWidget(label("memory_edit_rename_hint"))
        layout.addLayout(self._build_name())
        layout.addLayout(self._build_kinds())
        layout.addWidget(self._build_old_name())
        self.loses = label()
        self.loses.setProperty("alert", True)
        layout.addWidget(self.loses)
        layout.addStretch(1)
        self.delete_button = button("memory_edit_entry_delete", self._delete)
        row = QHBoxLayout()
        row.addWidget(self.delete_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.save_button = button("memory_edit_save", self._save, "primary")
        return (self.save_button,)

    def _build_name(self):
        title = label("memory_edit_entry_name")
        self.name = QLineEdit()
        self.name.setAccessibleName(title.text())
        title.setBuddy(self.name)
        self.name.textChanged.connect(lambda text: self._act(lambda: self.vm.edit_name(text)))
        self.length = length_line()
        layout = QVBoxLayout()
        set_spacing(layout, gap="xs")
        for widget in (title, self.name, self.length):
            layout.addWidget(widget)
        return layout

    def _build_kinds(self):
        row = QHBoxLayout()
        set_spacing(row, gap="lg")
        title = label("memory_edit_entry_kind")
        title.setWordWrap(False)
        row.addWidget(title)
        group = QButtonGroup(self)
        self.radios = {kind: QRadioButton(MESSAGES["memory_edit_" + key]) for kind, key in KIND_KEYS.items()}
        for kind, radio in self.radios.items():
            radio.setAccessibleDescription(title.text())
            radio.clicked.connect(lambda _checked, kind=kind: self._act(lambda: self.vm.choose_kind(kind)))
            radio.installEventFilter(self)
            group.addButton(radio)
            row.addWidget(radio)
        row.addStretch(1)
        return row

    def _build_old_name(self):
        """The choice to keep the old name, or the line saying why there is none."""
        self.old_name, layout = column(spacing=SPACING["xs"])
        self.keep_old = QCheckBox(MESSAGES["memory_edit_keep_old"])
        self.keep_old.clicked.connect(lambda keep: self._act(lambda: self.vm.choose_keep_old(keep)))
        self.keep_note = label(role="caption")
        self.keep_note.setIndent(NOTE_INDENT)
        self.old_note = label()
        for widget in (self.keep_old, self.keep_note, self.old_note):
            layout.addWidget(widget)
        return self.old_name

    def setVisible(self, visible):
        super().setVisible(visible)
        if visible and self.name is not None:
            self.name.end(False)  # showing a dialog selects the text, and one key would then replace the name

    def _focus_first(self):
        chain_focus(self.name, *self.radios.values(), self.keep_old, self.delete_button, self.save_button,
                    self.close_button)
        (self.close_button if self._shown.message else self.name).setFocus()

    def _show(self, state, previous, focused):
        if previous is None:  # afterwards the box is the source of the name
            self.name.blockSignals(True)
            self.name.setText(state.name)
            self.name.blockSignals(False)
        self.notice.setText(wrappable(state.notice))
        for kind, radio in self.radios.items():
            check_radio(radio, state.kind == kind)
        if not state.message:
            show_length(self.length, state.name_length, state.name_over)
        self.old_name.setVisible(bool(state.keep_note or state.old_note))
        self.keep_old.setVisible(bool(state.keep_note))
        self.keep_old.setChecked(state.keep_old)
        self.keep_old.setAccessibleDescription(state.keep_note)
        for line, text in ((self.keep_note, state.keep_note), (self.old_note, state.old_note),
                           (self.loses, state.loses)):
            line.setText(wrappable(text))
            line.setVisible(bool(text))
        self.save_button.setVisible(not state.message)
        enable(self.save_button, state.save_enabled, focused, self.name)
        enable(self.delete_button, state.delete_enabled, focused, self.name)

    def _save(self):
        with waiting():
            about = self.vm.save()
            self._sync()
        if self.vm.added_id is not None:
            self.accept()
        elif about == "name":
            self.name.setFocus()
            self.name.end(False)
        elif about == "kind":
            self.radios[self._shown.kind].setFocus()
        elif about == "close":
            self.close_button.setFocus()

    def _delete(self):
        with waiting():
            self._act(self.vm.delete)
        if self._shown.question:
            confirmed = ask_to_delete(self, self._shown.question, "memory_edit_entry_delete_yes")
            with waiting():
                self.vm.answer(confirmed)
                self._sync()
        if self.vm.deleted:
            self.accept()
        else:
            self.delete_button.setFocus()

    def eventFilter(self, watched, event):
        radios = tuple(self.radios.values())
        if event.type() == QEvent.Type.KeyPress and watched in radios and event.key() in ARROW_KEYS:
            step_radio(radios, watched, event.key())  # Qt moves by position, so only some arrows would work
            return True
        return super().eventFilter(watched, event)
