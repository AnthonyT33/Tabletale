"""The Build notes dialog: a thin PySide6 view over NotesViewModel."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QHBoxLayout, QPushButton, QRadioButton,
                               QStyle, QVBoxLayout, QWidget)

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.name_box import Choices
from app.theme import MIN_SIZES, SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)


class _SteadyChoices(Choices):
    """A drop-down the wheel never changes: a wrong choice here ends up in notes that can't be rebuilt."""

    def wheelEvent(self, event):
        event.ignore()

    def initStyleOption(self, option):
        super().initStyleOption(option)
        field = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                            QStyle.SubControl.SC_ComboBoxEditField, self)
        # Qt paints the text one pixel inside each side of the field and cuts it off mid-letter
        option.currentText = option.fontMetrics.elidedText(option.currentText, Qt.TextElideMode.ElideRight,
                                                           field.width() - 2)


def _text(key):
    label = make_label()
    label.setText(MESSAGES[key])
    return label


class NotesDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self.setModal(True)
        state = vm.state()
        self.setWindowTitle(state.title)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        self.close_button = QPushButton(MESSAGES["local_ai_close"])
        self.close_button.clicked.connect(self.reject)
        if state.face == "start":
            self._build_start(layout, state)
            key, first = "build_notes", self.gm
        else:
            self._build_short(layout, state)
            key, first = "build_notes_short", self.close_button
        self.resize(*MIN_SIZES[key])
        apply_min_size(self, key, wrap=True)
        first.setFocus()

    def _build_short(self, layout, state):
        message = make_label()
        message.setText(state.message)
        set_role(self.close_button, "primary")
        self.close_button.setDefault(True)
        layout.addWidget(message)
        layout.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.close_button)
        layout.addLayout(row)

    def _build_start(self, layout, state):
        for key in ("build_notes_intro", "build_notes_before"):
            layout.addWidget(_text(key))
        if state.no_players:
            warning = _text("build_notes_no_players")
            warning.setProperty("alert", True)
            layout.addWidget(warning)
        layout.addLayout(self._gm_row(state))
        self.radios = {}
        models = self._models_box(state)
        layout.addWidget(models)
        models.setVisible(len(state.models) > 1)
        layout.addWidget(_text("build_notes_how_long"))
        layout.addStretch(1)
        self.notice = make_label("notice")
        self.notice.hide()
        layout.addWidget(self.notice)
        self.start = QPushButton(MESSAGES["build_notes_start"])
        set_role(self.start, "primary")
        self.start.setEnabled(state.selected >= 0)
        self.start.clicked.connect(self._start)
        row = QHBoxLayout()
        set_spacing(row, gap="sm")
        row.addStretch(1)
        row.addWidget(self.start)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self._chain_focus()

    def _gm_row(self, state):
        label = _text("build_notes_gm_label")
        label.ensurePolished()
        label.setMinimumWidth(label.fontMetrics().horizontalAdvance(label.text()) + 2)
        self.gm = _SteadyChoices(self._pick)
        self.gm.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.gm.setMinimumContentsLength(16)
        self.gm.setPlaceholderText(MESSAGES["build_notes_gm_choose"])
        self.gm.setAccessibleName(label.text())
        self.gm.show_options(list(state.choices), state.selected)
        label.setBuddy(self.gm)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="sm")
        row.addWidget(label, 0)
        row.addWidget(self.gm, 1)
        return row

    def _models_box(self, state):
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING["xs"])
        column.addWidget(_text("build_notes_model_label"))
        group = QButtonGroup(self)
        for model in state.models if len(state.models) > 1 else ():
            radio = self.radios[model] = QRadioButton(MESSAGES[f"ai_opt_{model}_gpu"])
            radio.setChecked(model == state.model)
            radio.clicked.connect(lambda _checked, model=model: self._pick_model(model))
            radio.installEventFilter(self)
            group.addButton(radio)
            column.addWidget(radio)
        self._focus_checked_radio()
        return box

    def _focus_checked_radio(self):
        # Qt would Tab from outside the pair to its first radio, checked or not
        for radio in self.radios.values():
            radio.setFocusPolicy(Qt.FocusPolicy.StrongFocus if radio.isChecked() else Qt.FocusPolicy.ClickFocus)

    def _chain_focus(self):
        chain = (self.gm, *self.radios.values(), self.start, self.close_button)
        for before, after in zip(chain, chain[1:]):
            QWidget.setTabOrder(before, after)

    def _pick(self, index):
        self.vm.choose(index)
        self._refresh()

    def _pick_model(self, model):
        self.vm.choose_model(model)
        self._focus_checked_radio()
        self._refresh()

    def _start(self):
        self.vm.start()
        self._refresh()

    def _refresh(self):
        state = self.vm.state()
        if state.finished:
            self.accept()
            return
        self.start.setEnabled(state.selected >= 0)
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))

    def eventFilter(self, watched, event):
        # Qt moves between radios by position, so only some arrows work on two stacked rows
        if event.type() == QEvent.Type.KeyPress and event.key() in ARROW_KEYS and watched in self.radios.values():
            other = next(radio for radio in self.radios.values() if radio is not watched)
            other.setFocus()
            other.click()
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        # Enter on a choice must never start a run that can't be repeated
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and isinstance(self.focusWidget(), (QRadioButton, QComboBox))):
            event.accept()
            return
        super().keyPressEvent(event)
