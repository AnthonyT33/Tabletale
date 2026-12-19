"""The DM's voice sample dialog: a thin PySide6 view over VoiceSampleViewModel."""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout)

from app.encyclopedia_panel import make_label
from app.import_vm import import_filter
from app.messages import MESSAGES
from app.name_box import NameBox
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing


def native_picker(parent, title, directory, name_filter):
    """The native single-file picker; returns the chosen path, or "" when the user cancels."""
    return QFileDialog.getOpenFileName(parent, title, directory, name_filter)[0]


def _button(text):
    button = QPushButton(text)
    button.setAutoDefault(False)
    return button


def _wrapped(role=None):
    """A plain-text word-wrapped label that never widens its dialog."""
    label = make_label(role)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class VoiceSampleDialog(QDialog):
    """`pick_file(parent, title, directory, filter)` returns one path or ""; it is a seam for tests."""

    def __init__(self, vm, parent=None, *, pick_file=native_picker):
        self._select_pending = True
        super().__init__(parent)
        self.vm = vm
        self._pick_file = pick_file
        state = vm.state()
        self.setWindowTitle(state.title)
        self.status = _wrapped()
        self.person = NameBox(self._pick_person, vm.set_person, MESSAGES["naming_name_placeholder"])
        self.person.setAccessibleName(MESSAGES["voice_sample_person_label"])
        self.person.show_names(state.people)
        chosen = state.people.index(state.person) if state.person in state.people else -1
        self.person.show_options(state.people, chosen)
        self.choose = _button(MESSAGES["voice_sample_choose"])
        self.choose.clicked.connect(self._choose)
        self.choose.setAccessibleDescription(state.help)
        self.file_name = _wrapped()
        self.help = make_label("caption")
        self.help.setText(state.help)
        self.notice = make_label("notice")
        self.save = QPushButton(MESSAGES["voice_sample_save"])
        set_role(self.save, "primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self._save)
        cancel = _button("Cancel")
        cancel.clicked.connect(self.reject)
        self._arrange(cancel)
        apply_min_size(self, "voice_sample", wrap=True)
        self._refresh()
        self.person.setFocus()

    def _arrange(self, cancel):
        """Lay the widgets out, with both row labels as wide as the wider one so the box and button line up."""
        person_label, file_label = QLabel(MESSAGES["voice_sample_person_label"]), QLabel(
            MESSAGES["voice_sample_file_label"])
        person_label.setBuddy(self.person)
        file_label.setBuddy(self.choose)
        for label in (person_label, file_label):
            label.ensurePolished()
        column = max(person_label.sizeHint().width(), file_label.sizeHint().width())
        person_label.setMinimumWidth(column)
        file_label.setMinimumWidth(column)
        person_row = QHBoxLayout()
        person_row.setContentsMargins(0, 0, 0, 0)
        set_spacing(person_row, gap="sm")
        person_row.addWidget(person_label, 0, Qt.AlignmentFlag.AlignVCenter)
        person_row.addWidget(self.person, 1)
        file_row = QHBoxLayout()
        file_row.setContentsMargins(0, 0, 0, 0)
        set_spacing(file_row, gap="sm")
        file_row.addWidget(file_label, 0, Qt.AlignmentFlag.AlignVCenter)
        file_row.addWidget(self.choose, 0)
        file_row.addWidget(self.file_name, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        file_row.addStretch(0)
        field = QVBoxLayout()
        field.setContentsMargins(0, 0, 0, 0)
        field.setSpacing(SPACING["xs"])
        field.addLayout(file_row)
        field.addWidget(self.help)
        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addStretch(1)
        footer.addWidget(self.save)
        footer.addWidget(cancel)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.status)
        layout.addLayout(person_row)
        layout.addLayout(field)
        layout.addStretch(1)
        layout.addWidget(self.notice)
        layout.addLayout(footer)
        self.setTabOrder(self.person, self.choose)
        self.setTabOrder(self.choose, self.save)
        self.setTabOrder(self.save, cancel)

    def event(self, event):
        """Re-select the person once the window is shown and activated: the name box deselects on activation."""
        handled = super().event(event)
        if self._select_pending and event.type() in (QEvent.Type.Show, QEvent.Type.WindowActivate):
            if event.type() == QEvent.Type.WindowActivate:
                self._select_pending = False
            QTimer.singleShot(0, self._select_person)
        return handled

    def _select_person(self):
        if self.person.lineEdit().hasFocus():
            self.person.lineEdit().selectAll()

    def _pick_person(self, index):
        self.vm.set_person(self.person.itemText(index))

    def _choose(self):
        path = self._pick_file(self, MESSAGES["voice_sample_title"], "", import_filter())
        if path:
            self.vm.choose_file(path)
        self._refresh()
        self.choose.setFocus()

    def _save(self):
        self.vm.set_person(self.person.lineEdit().text())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.vm.save()
        finally:
            QApplication.restoreOverrideCursor()
        self._refresh()
        if self.vm.state().finished:
            self.accept()
        else:
            self.save.setFocus()

    def _refresh(self):
        state = self.vm.state()
        self.status.setText(state.status)
        self.file_name.setText(state.file_name)
        self.file_name.setVisible(bool(state.file_name))
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
