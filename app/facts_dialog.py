"""The Edit facts dialog: a thin PySide6 view over FactsViewModel."""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QAbstractItemView, QButtonGroup, QHBoxLayout, QVBoxLayout

from app.encyclopedia_panel import make_list
from app.memory_edit_widgets import (EditDialog, ask_to_delete, chain_focus, enable, length_line, set_box_text,
                                     show_length, show_rows, text_box)
from app.memory_review_widgets import NameRadio, button, check_radio, column, label, step_radio, waiting
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import set_spacing

ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)


class FactsDialog(EditDialog):
    def __init__(self, vm, parent=None):
        super().__init__(vm, "facts", parent)

    def _build(self, body):
        layout = QHBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="lg")
        layout.addLayout(self._build_list(), 3)
        layout.addLayout(self._build_side(), 2)
        return ()

    def _build_list(self):
        self.facts = make_list()
        self.facts.setAccessibleName(MESSAGES["encyclopedia_facts"])
        self.facts.currentRowChanged.connect(lambda row: self._act(lambda: self.vm.select(row)))
        self.facts.installEventFilter(self)
        self.empty = label(role="empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.locked = label("memory_edit_locked", "caption")
        left = QVBoxLayout()
        set_spacing(left, gap="xs")
        left.addWidget(self.facts, 1)
        left.addWidget(self.empty, 1)
        left.addWidget(self.locked)
        return left

    def _build_side(self):
        self.add_button = button("memory_edit_add", self._add, "primary")
        self.add_button.ensurePolished()
        self.add_button.setMinimumSize(self.add_button.sizeHint())  # losing the gold must not move its neighbours
        self.change_button = button("memory_edit_change", self._change)
        self.delete_button = button("memory_edit_delete", self._delete)
        buttons = QHBoxLayout()
        set_spacing(buttons, gap="sm")
        for made in (self.add_button, self.change_button, self.delete_button):
            buttons.addWidget(made)
        buttons.addStretch(1)
        self.hint = label("memory_edit_facts_hint", "caption")
        side = QVBoxLayout()
        side.setSpacing(SPACING["md"])
        side.addLayout(buttons)
        side.addWidget(self.hint)
        side.addWidget(self._build_form(), 1)
        side.addStretch(0)
        return side

    def _build_form(self):
        self.form, layout = column(spacing=SPACING["xs"])
        self.form_label = label()
        self.box = text_box(4)
        self.form_label.setBuddy(self.box)
        self.box.textChanged.connect(lambda: self._act(lambda: self.vm.edit(self.box.toPlainText())))
        self.length = length_line()
        for widget, stretch in ((self.form_label, 0), (self.box, 1), (self.length, 0)):
            layout.addWidget(widget, stretch)
        layout.addSpacing(SPACING["md"] - SPACING["xs"])
        layout.addWidget(label("memory_edit_who"))
        group = QButtonGroup(self)
        self.radios = tuple(NameRadio() for _ in range(3))
        for index, radio in enumerate(self.radios):
            radio.clicked.connect(lambda _checked, index=index: self._act(lambda: self.vm.choose_who(index)))
            radio.installEventFilter(self)
            group.addButton(radio)
            layout.addWidget(radio)
        layout.addSpacing(SPACING["md"] - SPACING["xs"])
        self.save_button = button("memory_edit_save", self._save, "primary")
        self.cancel_button = button("memory_edit_cancel", self._cancel)
        ends = QHBoxLayout()
        set_spacing(ends, gap="sm")
        ends.addStretch(1)
        ends.addWidget(self.save_button)
        ends.addWidget(self.cancel_button)
        layout.addLayout(ends)
        return self.form

    def _focus_first(self):
        chain_focus(self.facts, self.add_button, self.change_button, self.delete_button, self.box, *self.radios,
                    self.save_button, self.cancel_button, self.close_button)
        if self._shown.message:
            self.close_button.setFocus()
        else:
            self._focus_list()

    def _focus_list(self):
        (self.facts if self._shown.rows else self.add_button).setFocus()

    def _show(self, state, previous, focused):
        editing = bool(state.form)
        show_rows(self.facts, state.rows)
        self.facts.setVisible(bool(state.rows))
        self.empty.setText(state.empty)
        self.empty.setVisible(bool(state.empty))
        if previous is None or (previous.rows, previous.selected, previous.form) != (
                state.rows, state.selected, state.form):
            self._show_selection(state)
        self.locked.setVisible(editing)
        self.hint.setVisible(not editing)
        self.form.setVisible(editing)
        if editing:
            self._show_form(state, previous)
        self._show_gold(not editing)
        fallback = self.box if editing else self.facts if state.rows else self.add_button
        picked = not editing and state.selected >= 0
        free = not state.busy_note
        for widget, on in ((self.add_button, not editing), (self.change_button, picked),
                           (self.delete_button, picked and free), (self.save_button, free)):
            enable(widget, on, focused, fallback)

    def _show_selection(self, state):
        """While the form is open the list scrolls and keeps the changed fact marked, but picks nothing."""
        bar = self.facts.verticalScrollBar()
        top = bar.value()
        self.facts.blockSignals(True)
        self.facts.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.facts.setCurrentRow(state.selected)
        if state.selected < 0:
            self.facts.clearSelection()
        if state.form:
            self.facts.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.facts.blockSignals(False)
        bar.setValue(top)

    def _show_form(self, state, previous):
        self.form_label.setText(state.form)
        if previous is None or previous.form_number != state.form_number:
            set_box_text(self.box, state.text)
            self.box.moveCursor(QTextCursor.MoveOperation.End)
        show_length(self.length, state.length, state.over)
        for index, radio in enumerate(self.radios):
            radio.setVisible(index < len(state.who))
            if index < len(state.who):
                radio.set_label(state.who[index])
                check_radio(radio, index == state.chosen)

    def _show_gold(self, on_add):
        role = "primary" if on_add else None
        if self.add_button.property("role") != role:
            self.add_button.setProperty("role", role)
            self.add_button.style().unpolish(self.add_button)
            self.add_button.style().polish(self.add_button)

    def _add(self):
        self._act(self.vm.add)
        self.box.setFocus()

    def _change(self):
        self._act(self.vm.change)
        self.box.setFocus()

    def _cancel(self):
        adding = self._shown.form == MESSAGES["memory_edit_form_add"]
        self._act(self.vm.cancel)
        (self.add_button if adding else self.change_button).setFocus()

    def _save(self):
        adding = self._shown.form == MESSAGES["memory_edit_form_add"]
        with waiting():
            self.vm.save()
            self._sync()
        if self._shown.form:
            self.box.setFocus()
            self._reveal_changed_later()  # a refusal can rewrite the rows without resizing the list
            return
        self._reveal()
        if adding:
            self.add_button.setFocus()
        else:
            self._focus_list()

    def _delete(self):
        self._act(self.vm.delete)
        if not self._shown.question:
            return
        confirmed = ask_to_delete(self, self._shown.question, "memory_edit_delete_yes")
        with waiting():
            self.vm.answer(confirmed)
            self._sync()
        if confirmed:
            self._reveal()
            self._focus_list()

    def _reveal(self):
        item = self.facts.currentItem()
        if item is not None:
            self.facts.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)

    def _reveal_changed_later(self):
        # the list only updates its scroll range after the resize or new text has been handled
        QTimer.singleShot(0, self.facts, self._reveal_changed)

    def _reveal_changed(self):
        """Scroll the fact being changed fully into view, or to its top when it is taller than the list."""
        item = self.facts.item(self._shown.selected) if self._shown.form else None
        if item is None:
            return
        tall = self.facts.visualItemRect(item).height() > self.facts.viewport().height()
        hint = QAbstractItemView.ScrollHint
        self.facts.scrollToItem(item, hint.PositionAtTop if tall else hint.EnsureVisible)

    def eventFilter(self, watched, event):
        if watched is self.facts and event.type() == QEvent.Type.Resize:
            self._reveal_changed_later()
        if event.type() == QEvent.Type.KeyPress and watched in self.radios and event.key() in ARROW_KEYS:
            step_radio(self.radios, watched, event.key())  # Qt moves by position, so only some arrows would work
            return True
        return super().eventFilter(watched, event)
