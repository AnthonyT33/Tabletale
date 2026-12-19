"""The Free up space dialog: a thin PySide6 view over ReclaimViewModel."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QMessageBox, QProgressBar, QRadioButton,
                               QVBoxLayout)

from app.encyclopedia_panel import make_label
from app.import_dialog import _button
from app.messages import MESSAGES
from app.reclaim_vm import MODES
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

TICK_MS = 100
NOTE_INDENT = 35  # border 1 + padding 6 + indicator 20 + spacing 8: the caption lines up with the radio's text
BAR_FULL = 1000


class ReclaimDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self._asking = False
        self._phase = None
        self.summary = make_label()
        self.group = QButtonGroup(self)
        self.radios = {}
        self.notes = {}
        options = QVBoxLayout()
        options.setContentsMargins(0, 0, 0, 0)
        set_spacing(options, gap="sm")
        for mode in MODES:
            radio = QRadioButton()
            radio.clicked.connect(lambda _checked, mode=mode: self._choose(mode))
            note = make_label("caption")
            note.setContentsMargins(NOTE_INDENT, 0, 0, 0)
            self.group.addButton(radio)
            self.radios[mode], self.notes[mode] = radio, note
            block = QVBoxLayout()
            block.setContentsMargins(0, 0, 0, 0)
            block.setSpacing(SPACING["xs"])
            block.addWidget(radio)
            block.addWidget(note)
            options.addLayout(block)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.notice = make_label("notice")
        self.apply = _button(MESSAGES["reclaim_apply"])
        set_role(self.apply, "primary")
        self.apply.clicked.connect(self._apply)
        self.close_button = _button("Close")
        self.close_button.clicked.connect(self.reject)

        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addStretch(1)
        footer.addWidget(self.apply)
        footer.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.summary)
        layout.addLayout(options)
        layout.addStretch(1)
        layout.addWidget(self.bar)
        layout.addWidget(self.notice)
        layout.addLayout(footer)
        apply_min_size(self, "reclaim", wrap=True)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()

    def _choose(self, mode):
        self.vm.choose(mode)
        self._tick()

    def _apply(self):
        self.vm.apply()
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
        self.summary.setText(state.summary)
        for mode, label, note, offered in state.options:
            usable = offered and state.options_enabled
            radio = self.radios[mode]
            radio.setText(label)
            radio.setEnabled(usable)
            radio.setChecked(state.choice == mode)
            radio.setAccessibleDescription(note)
            self.notes[mode].setText(note)
            self.notes[mode].setEnabled(usable)
        self.apply.setEnabled(state.apply_enabled)
        self.close_button.setEnabled(state.close_enabled)
        busy = state.phase in ("loading", "running")
        self.bar.setRange(0, 0 if busy else BAR_FULL)
        self.bar.setValue(0)
        self.notice.setText(state.status)
        self.notice.setVisible(bool(state.status))
        if state.phase == "ready" and self._phase != "ready":
            self.radios[state.choice].setFocus()
        self._phase = state.phase
        if state.modal and not self._asking:
            self._ask(state.confirm_text)

    def _ask(self, text):
        self._asking = True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.NoIcon)
        box.setWindowTitle(MESSAGES["reclaim_delete_confirm_title"])
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        yes = box.addButton(MESSAGES["reclaim_delete_yes"], QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(MESSAGES["reclaim_delete_no"], QMessageBox.ButtonRole.RejectRole)
        yes.setAutoDefault(False)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        self.vm.answer_confirm(box.clickedButton() is yes)
        self._asking = False
        self._tick()
