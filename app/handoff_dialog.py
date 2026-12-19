"""The AI hand-off dialog: a thin PySide6 view over HandoffViewModel."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QPushButton, QTabWidget, QVBoxLayout, QWidget)

from app.handoff_vm import RESET_MODAL
from app.messages import MESSAGES
from app.theme_qt import apply_min_size, set_role, set_spacing


def copy_to_clipboard(text):
    """Put text on the clipboard; False when the clipboard did not take it."""
    clipboard = QGuiApplication.clipboard()
    clipboard.setText(text)
    return clipboard.text() == text


def _button(text, on_click):
    button = QPushButton(text)
    button.clicked.connect(on_click)
    button.setAutoDefault(False)
    button.setDefault(False)
    return button


def _label(text, wrap=True):
    label = QLabel(text)
    label.setWordWrap(wrap)
    return label


def _show_text(box, text):
    if box.toPlainText() != text:
        box.blockSignals(True)
        box.setPlainText(text)
        box.blockSignals(False)


class HandoffDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self.notes = QPlainTextEdit()
        self.notes.textChanged.connect(lambda: self._typed(self.vm.edit_notes, self.notes))
        self.paste = QPlainTextEdit()
        self.paste.textChanged.connect(lambda: self._typed(self.vm.edit_paste, self.paste))
        self.prompt = QPlainTextEdit()
        self.prompt.textChanged.connect(lambda: self._typed(self.vm.edit_prompt, self.prompt))
        self.assistant = QComboBox()
        self.assistant.addItems(list(vm.state().assistants))
        self.assistant.activated.connect(self._choose)
        self.guide = _label("")
        self.notice = _label("")
        set_role(self.notice, "notice")
        self.buttons = {
            "save_notes": _button(MESSAGES["handoff_notes_save"], self._save_notes),
            "copy": _button(MESSAGES["handoff_copy"], self._copy),
            "save_paste": _button(MESSAGES["handoff_paste_save"], self._save_paste),
            "save_prompt": _button(MESSAGES["handoff_prompt_save"], self._save_prompt),
            "reset": _button(MESSAGES["handoff_prompt_reset"], self._reset),
        }
        set_role(self.buttons["copy"], "primary")
        tabs = QTabWidget()
        tabs.addTab(self._session_tab(), MESSAGES["handoff_session_tab"])
        tabs.addTab(self._campaign_tab(), MESSAGES["handoff_campaign_tab"])
        footer = QHBoxLayout()
        footer.addWidget(self.notice, 1)
        footer.addWidget(_button("Close", self.reject), 0, Qt.AlignmentFlag.AlignRight)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(tabs, 1)
        layout.addLayout(footer)
        self._refresh()
        apply_min_size(self, "handoff")

    def _session_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        set_spacing(layout, "lg", "sm")
        layout.addWidget(_label(MESSAGES["handoff_notes_label"]))
        layout.addWidget(self.notes, 1)
        layout.addWidget(self.buttons["save_notes"])
        layout.addWidget(_label(MESSAGES["handoff_assistant_label"], wrap=False))
        layout.addWidget(self.assistant)
        layout.addWidget(self.guide)
        layout.addWidget(self.buttons["copy"])
        return tab

    def _campaign_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        set_spacing(layout, "lg", "sm")
        layout.addWidget(_label(MESSAGES["handoff_paste_label"]))
        layout.addWidget(self.paste, 1)
        layout.addWidget(self.buttons["save_paste"])
        layout.addWidget(_label(MESSAGES["handoff_prompt_label"]))
        layout.addWidget(self.prompt, 1)
        row = QHBoxLayout()
        row.addWidget(self.buttons["save_prompt"])
        row.addWidget(self.buttons["reset"])
        row.addStretch(1)
        layout.addLayout(row)
        return tab

    def _typed(self, edit, box):
        edit(box.toPlainText())
        self._refresh()

    def _choose(self, index):
        self.vm.choose_assistant(index)
        self._refresh()

    def _save_notes(self):
        self.vm.save_notes()
        self._refresh()

    def _copy(self):
        self.vm.copy()
        self._refresh()

    def _save_paste(self):
        self.vm.save_paste()
        self._refresh()

    def _save_prompt(self):
        self.vm.save_prompt()
        self._refresh()

    def _reset(self):
        self.vm.request_reset()
        self._refresh()

    def reject(self):
        if self.vm.request_close():
            super().reject()
        else:
            self._refresh()

    def _refresh(self):
        """Show the view-model's state, then answer whichever question it is asking."""
        state = self.vm.state()
        self.setWindowTitle(state.title)
        _show_text(self.notes, state.notes)
        _show_text(self.paste, state.paste)
        _show_text(self.prompt, state.prompt)
        self.notes.setEnabled(state.notes_enabled)
        self.prompt.setEnabled(state.prompt_enabled)
        self.buttons["save_notes"].setEnabled(state.notes_enabled)
        self.buttons["save_prompt"].setEnabled(state.prompt_enabled)
        self.buttons["reset"].setEnabled(state.reset_enabled)
        self.assistant.setCurrentIndex(state.assistant)
        self.guide.setText(state.guide)
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
        if state.modal is not None:
            self._ask(state)

    def _ask(self, state):
        box = QMessageBox(self)
        box.setText(state.modal_text)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        yes = box.exec() == QMessageBox.StandardButton.Yes
        if state.modal == RESET_MODAL:
            self.vm.answer_reset(yes)
        elif self.vm.answer_discard(yes):
            super().reject()
            return
        self._refresh()
