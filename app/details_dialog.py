"""The status and summary dialog: a thin PySide6 view over DetailsViewModel."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from app.memory_edit_widgets import (EditDialog, chain_focus, enable, length_line, lines_high, set_box_text,
                                     show_length, text_box)
from app.memory_review_widgets import button, label, waiting
from app.theme import SPACING
from app.theme_qt import set_spacing


def _caption(key=None):
    made = label(key, "caption")
    made.setWordWrap(False)
    return made


class _Field:
    """One text: its label and mark, box and length, with a second column for a newer saved version."""

    def __init__(self, name, box, fixed_height):
        title = label("memory_edit_" + name)
        title.setWordWrap(False)
        self.box = box
        self.box.setAccessibleName(title.text())
        title.setBuddy(self.box)
        self.mark = _caption()
        self.length = length_line()
        self.caption = _caption("memory_edit_saved_version")
        self.saved_box = text_box(2)
        self.saved_box.setReadOnly(True)
        self.saved_box.setAccessibleName(f"{title.text()}, {self.caption.text()}")
        self.caption.setBuddy(self.saved_box)
        if fixed_height:
            for made in (self.box, self.saved_box):
                made.setFixedHeight(fixed_height)
        else:
            self.saved_box.setMinimumHeight(self.box.minimumHeight())
        header = QHBoxLayout()
        set_spacing(header, gap="sm")
        header.addWidget(title, 1)
        header.addWidget(self.mark)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setVerticalSpacing(SPACING["xs"])
        self.grid.setHorizontalSpacing(SPACING["lg"])
        self.grid.addLayout(header, 0, 0)
        self.grid.addWidget(self.caption, 0, 1, Qt.AlignmentFlag.AlignBottom)
        self.grid.addWidget(self.box, 1, 0)
        self.grid.addWidget(self.saved_box, 1, 1)
        self.grid.addWidget(self.length, 2, 0)
        self.grid.setRowStretch(1, 1)
        self._show_saved(None)

    def _show_saved(self, text):
        shown = text is not None
        if shown and self.saved_box.toPlainText() != text:
            self.saved_box.setPlainText(text)
        for widget in (self.caption, self.saved_box):
            widget.setVisible(shown)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, int(shown))

    def show(self, text, length, over, mark, saved, before):
        """Show the field's part of the state; `before` is the text last shown, None on opening."""
        # typing already matches the box, so only an outside change resets it
        if before != text and self.box.toPlainText() != text:
            set_box_text(self.box, text)
            self.box.moveCursor(QTextCursor.MoveOperation.End)
        self.mark.setText(mark)
        self.mark.setVisible(bool(mark))
        self.box.setAccessibleDescription(mark)
        show_length(self.length, length, over)
        appeared = saved is not None and self.saved_box.isHidden()
        self._show_saved(saved)
        if appeared:  # the box is now half as wide, so its lines rewrap
            QTimer.singleShot(0, self.box, self.box.ensureCursorVisible)


class DetailsDialog(EditDialog):
    def __init__(self, vm, parent=None):
        super().__init__(vm, "details", parent)

    def _build(self, body):
        status_box = text_box(2)
        self.fields = {"status": _Field("status", status_box, lines_high(status_box, 2)),
                       "summary": _Field("summary", text_box(3), None)}
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="md")
        layout.addWidget(label("memory_edit_details_hint"))
        for name, stretch in (("status", 0), ("summary", 1)):
            field = self.fields[name]
            edit = getattr(self.vm, "edit_" + name)
            field.box.textChanged.connect(
                lambda box=field.box, edit=edit: self._act(lambda: edit(box.toPlainText())))
            layout.addLayout(field.grid, stretch)
        self.save_button = button("memory_edit_save", self._save, "primary")
        return (self.save_button,)

    def _focus_first(self):
        status, summary = self.fields["status"], self.fields["summary"]
        chain_focus(status.box, status.saved_box, summary.box, summary.saved_box, self.save_button,
                    self.close_button)
        if self._shown.message:
            self.close_button.setFocus()
        else:
            status.box.setFocus()

    def _show(self, state, previous, focused):
        for name, field in self.fields.items():
            field.show(getattr(state, name), getattr(state, f"{name}_length"), getattr(state, f"{name}_over"),
                       getattr(state, f"{name}_mark"), getattr(state, f"{name}_saved"),
                       None if previous is None else getattr(previous, name))
        self.save_button.setVisible(not state.message)
        fallback = self.fields[self.vm.first_unsaved() or "status"].box
        enable(self.save_button, state.save_enabled, focused, fallback)

    def _focus(self, name):
        if name is not None:
            self.fields[name].box.setFocus(Qt.FocusReason.OtherFocusReason)

    def _save(self):
        self._focus(self.vm.first_unsaved())  # Save disables itself once it has saved
        with waiting():
            name = self.vm.save()
            self._sync()
        self._focus(name)
