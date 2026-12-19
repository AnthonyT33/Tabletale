"""The Re-split speakers dialog: a thin PySide6 view over ResplitViewModel."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy,
                               QVBoxLayout)

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing
from app.voice_sample_dialog import VoiceSampleDialog
from app.voice_widgets import make_notes_box, make_voices_line, show_notes, show_voices

NOTES_LINES = 4
COUNT_PADDING = 24  # the box's side padding and border


class ResplitDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self.voices = make_voices_line()
        self.engine_notes = make_notes_box(NOTES_LINES)
        self.engine_notes.setMinimumHeight(self.engine_notes.notes_height)
        self.count = QLineEdit(vm.state().count)
        self.count.ensurePolished()
        self.count.setFixedWidth(self.count.fontMetrics().horizontalAdvance("0000") + COUNT_PADDING)
        label = QLabel(MESSAGES["resplit_count_label"])
        label.setBuddy(self.count)
        self.help = make_label("caption")
        self.count.setAccessibleName(label.text())
        self.notice = make_label("notice")
        self.start = QPushButton(MESSAGES["resplit_start"])
        set_role(self.start, "primary")
        self.start.setDefault(True)
        self.start.clicked.connect(self._start)
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)

        count_row = QHBoxLayout()
        count_row.setContentsMargins(0, 0, 0, 0)
        set_spacing(count_row, gap="sm")
        count_row.addWidget(label)
        count_row.addWidget(self.count)
        count_row.addStretch(1)
        field = QVBoxLayout()
        field.setContentsMargins(0, 0, 0, 0)
        field.setSpacing(SPACING["xs"])
        field.addLayout(count_row)
        field.addWidget(self.help)
        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addStretch(1)
        footer.addWidget(self.start)
        footer.addWidget(cancel)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.voices)
        layout.addWidget(self.engine_notes, 1)
        layout.addLayout(field)
        layout.addLayout(self._sample_row())
        layout.addStretch(0)
        layout.addWidget(self.notice)
        layout.addLayout(footer)
        self.setTabOrder(self.engine_notes, self.count)
        self.setTabOrder(self.count, self.sample_button)
        self.setTabOrder(self.sample_button, self.start)
        self.setTabOrder(self.start, cancel)
        apply_min_size(self, "resplit", wrap=True)
        self._refresh()
        self._focus_count()

    def _sample_row(self):
        """The DM's voice sample button and its status line; both are hidden for a session that is not an import."""
        self.sample_button = QPushButton(MESSAGES["voice_sample_button"])
        self.sample_button.setAutoDefault(False)
        self.sample_button.clicked.connect(self._open_sample)
        self.sample_status = make_label("caption")
        self.sample_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.sample_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(self.sample_button, 0)
        row.addWidget(self.sample_status, 1)
        return row

    def _open_sample(self):
        sample = self.vm.open_sample()
        if sample is not None:
            VoiceSampleDialog(sample, self).exec()
        self.vm.refresh_sample()
        self._refresh()
        self.sample_button.setFocus()

    def _focus_count(self):
        self.count.setFocus()
        self.count.selectAll()

    def _start(self):
        self.vm.set_count(self.count.text())
        self.vm.request_start()
        self._refresh()
        if self.vm.state().notice:
            self._focus_count()

    def _refresh(self):
        """Show the view-model's state, then answer its confirmation question when it asks one."""
        state = self.vm.state()
        self.setWindowTitle(state.title)
        show_voices(self.voices, state.voices, state.alert)
        show_notes(self.engine_notes, state.notes)
        self.help.setText(state.help)
        self.count.setAccessibleDescription(state.help)
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
        self.sample_status.setText(state.sample_status)
        self.sample_status.setVisible(state.sample_shown)
        self.sample_button.setVisible(state.sample_shown)
        self.sample_button.setAccessibleDescription(state.sample_status)
        if state.finished:
            self.accept()
        elif state.modal is not None:
            self._ask(state)

    def _ask(self, state):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.NoIcon)
        box.setWindowTitle(state.title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(state.modal_text)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setEscapeButton(QMessageBox.StandardButton.No)
        box.exec()
        self.vm.answer_start(box.standardButton(box.clickedButton()) == QMessageBox.StandardButton.Yes)
        self._refresh()
        self._focus_count()
