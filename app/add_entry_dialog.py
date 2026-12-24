"""The Add an entry dialog: a thin PySide6 view over AddEntryViewModel."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLineEdit, QRadioButton, QVBoxLayout

from app.memory_edit_widgets import (EditDialog, chain_focus, enable, length_line, show_length, text_box,
                                     wrappable)
from app.memory_review_widgets import button, check_radio, label, step_radio, waiting
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import set_spacing

KINDS = ("person", "place", "faction")
ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)


class AddEntryDialog(EditDialog):
    def __init__(self, vm, parent=None):
        super().__init__(vm, "add_entry", parent)

    def _build(self, body):
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="md")
        layout.addWidget(label("memory_edit_entry_intro"))
        layout.addLayout(self._build_kinds())
        self.boxes, self.lengths = {}, {}
        layout.addLayout(self._build_names())
        layout.addLayout(self._build_summary(), 1)
        layout.addWidget(label("memory_edit_entry_check"))
        self.add_button = button("memory_edit_entry_add", self._add, "primary")
        return (self.add_button,)

    def _build_kinds(self):
        row = QHBoxLayout()
        set_spacing(row, gap="lg")
        title = label("memory_edit_entry_kind")
        title.setWordWrap(False)
        row.addWidget(title)
        group = QButtonGroup(self)
        self.radios = tuple(QRadioButton(MESSAGES["memory_edit_entry_" + kind]) for kind in KINDS)
        for kind, radio in zip(KINDS, self.radios):
            radio.setAccessibleDescription(title.text())
            radio.clicked.connect(lambda _checked, kind=kind: self._act(lambda: self.vm.choose_kind(kind)))
            radio.installEventFilter(self)
            group.addButton(radio)
            row.addWidget(radio)
        row.addStretch(1)
        return row

    def _add_box(self, field, box, edit):
        """Register `field`'s box and length line; returns its label."""
        title = label("memory_edit_entry_" + field)
        box.setAccessibleName(title.text())
        title.setBuddy(box)
        self.boxes[field], self.lengths[field] = box, length_line()
        text = box.toPlainText if field == "summary" else box.text
        box.textChanged.connect(lambda *_: self._act(lambda: edit(text())))
        return title

    def _build_names(self):
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(SPACING["lg"])
        grid.setVerticalSpacing(SPACING["xs"])
        for column, (field, edit) in enumerate((("name", self.vm.edit_name), ("names", self.vm.edit_names))):
            box = QLineEdit()
            for row, widget in enumerate((self._add_box(field, box, edit), box, self.lengths[field])):
                grid.addWidget(widget, row, column)
            grid.setColumnStretch(column, 1)
        hint = label("memory_edit_entry_names_hint", "caption")
        self.boxes["names"].setAccessibleDescription(hint.text())
        grid.addWidget(hint, 3, 1)
        return grid

    def _build_summary(self):
        layout = QVBoxLayout()
        set_spacing(layout, gap="xs")
        box = text_box(3)
        layout.addWidget(self._add_box("summary", box, self.vm.edit_summary))
        layout.addWidget(box, 1)
        layout.addWidget(self.lengths["summary"])
        return layout

    def _focus_first(self):
        chain_focus(*self.radios, *self.boxes.values(), self.add_button, self.close_button)
        (self.close_button if self._shown.message else self.radios[0]).setFocus()

    def _show(self, state, previous, focused):
        self.notice.setText(wrappable(state.notice))
        for kind, radio in zip(KINDS, self.radios):
            check_radio(radio, state.kind == kind)
        if not state.kind:  # with none chosen the group would otherwise be skipped by Tab
            self.radios[0].setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if not state.message:
            for field, line in self.lengths.items():
                show_length(line, getattr(state, f"{field}_length"), getattr(state, f"{field}_over"))
        self.add_button.setVisible(not state.message)
        enable(self.add_button, state.add_enabled, focused, self.boxes["name"])

    def _add(self):
        with waiting():
            field = self.vm.add()
            self._sync()
        if self.vm.added_id is not None:
            self.accept()
        elif field is not None:
            self._focus_end(self.boxes[field])

    def _focus_end(self, box):
        box.setFocus(Qt.FocusReason.OtherFocusReason)
        if isinstance(box, QLineEdit):
            box.end(False)
        else:
            box.moveCursor(QTextCursor.MoveOperation.End)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress and watched in self.radios and event.key() in ARROW_KEYS:
            step_radio(self.radios, watched, event.key())  # Qt moves by position, so only some arrows would work
            return True
        return super().eventFilter(watched, event)
