"""The Share dialog: a thin PySide6 view over ShareViewModel."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QHBoxLayout, QProgressBar, QVBoxLayout

from app.encyclopedia_panel import make_label
from app.import_dialog import _button
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

TICK_MS = 100
NOTE_INDENT = 35  # border 1 + padding 6 + indicator 20 + spacing 8: the note lines up with the box's text
BAR_FULL = 1000


def native_save(parent, title, path, name_filter):
    """The native save-file picker; returns the chosen path, or "" when cancelled."""
    return QFileDialog.getSaveFileName(parent, title, path, name_filter)[0]


class ShareDialog(QDialog):
    """`pick_save(parent, title, path, filter)` returns a path or ""; it is a seam for tests."""

    def __init__(self, vm, parent=None, *, pick_save=native_save):
        super().__init__(parent)
        self.vm = vm
        self._pick_save = pick_save
        self._ready = False
        self.intro = make_label()
        self.intro.setText(MESSAGES["share_intro"])
        self.include = QCheckBox()
        self.include.clicked.connect(self._include)
        self.include_note = make_label("caption")
        self.include_note.setContentsMargins(NOTE_INDENT, 0, 0, 0)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.notice = make_label("notice")
        self.save = _button(MESSAGES["share_save"])
        set_role(self.save, "primary")
        self.save.clicked.connect(self._save)
        self.close_button = _button("Close")
        self.close_button.clicked.connect(self.reject)

        choice = QVBoxLayout()
        choice.setContentsMargins(0, 0, 0, 0)
        choice.setSpacing(SPACING["xs"])
        choice.addWidget(self.include)
        choice.addWidget(self.include_note)
        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addStretch(1)
        footer.addWidget(self.save)
        footer.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.intro)
        layout.addLayout(choice)
        layout.addStretch(1)
        layout.addWidget(self.bar)
        layout.addWidget(self.notice)
        layout.addLayout(footer)
        apply_min_size(self, "share", wrap=True)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()

    def _include(self, checked):
        self.vm.set_include(checked)
        self._tick()

    def _save(self):
        filter_text = f"{MESSAGES['share_filter']} (*.zip)"
        self.vm.save(self._pick_save(self, MESSAGES["share_pick_title"], str(self.vm.suggested_path()), filter_text))
        self._tick()

    def reject(self):
        if self.vm.request_close():
            super().reject()
        else:
            self._tick()

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def _tick(self):
        state = self.vm.tick()
        self.setWindowTitle(state.title)
        self.include.setText(state.include_label)
        self.include.setChecked(state.include_checked)
        self.include.setEnabled(state.include_enabled)
        self.include_note.setText(state.note)
        self.include_note.setVisible(bool(state.note))
        self.include.setAccessibleDescription(state.note)
        self.save.setEnabled(state.save_enabled)
        self.close_button.setEnabled(state.close_enabled)
        busy = not state.save_enabled
        self.bar.setRange(0, 0 if busy else BAR_FULL)
        self.bar.setValue(0)
        self.notice.setText(state.status)
        self.notice.setVisible(bool(state.status))
        if state.save_enabled and not self._ready:
            (self.include if state.include_enabled else self.save).setFocus()
        self._ready = state.save_enabled
