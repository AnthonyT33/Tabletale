"""The Local AI dialog: a thin PySide6 view over LocalAiViewModel, one face per state kind."""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QProgressBar, QPushButton, QRadioButton,
                               QVBoxLayout)

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme import MIN_SIZES, SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

TICK_MS = 100
BAR_FULL = 1000
MODEL_KINDS = ("large_gpu", "small_gpu")
ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)
# face -> (the button with the first focus, the gold button that Enter presses even without focus)
FACES = {"checking": ("cancel", None), "unsupported": ("ack", "ack"), "offer": ("close_button", None),
         "working": ("cancel", None), "failed": ("try_again", "try_again"), "ready": ("ack", "ack")}


def _button(key, role=None):
    button = QPushButton(MESSAGES[key])
    if role is not None:
        set_role(button, role)
    return button


def _column(*widgets):
    column = QVBoxLayout()
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(SPACING["xs"])
    for widget in widgets:
        column.addWidget(widget)
    return column


class LocalAiDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self._kind = None
        self._shown = None
        self.setModal(True)
        self.setWindowTitle(MESSAGES["local_ai_title"])
        self._build()
        self.resize(*MIN_SIZES["local_ai"])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._sync)
        self.timer.start(TICK_MS)
        self._sync()
        apply_min_size(self, "local_ai", wrap=True)

    def _build(self):
        title = make_label("title")
        title.setText(MESSAGES["local_ai_title"])
        self.lead = make_label()
        self.group = QButtonGroup(self)
        self.radios = {}
        for kind in MODEL_KINDS:
            radio = self.radios[kind] = QRadioButton(MESSAGES[f"ai_opt_{kind}"])
            radio.clicked.connect(lambda _checked, kind=kind: self._act(lambda: self.vm.choose(kind)))
            self.group.addButton(radio)
            radio.installEventFilter(self)
        self.sizes = make_label()
        self.about = make_label("caption")
        self.tested = make_label("caption")
        self.tested.setText(MESSAGES["ai_models_tested"])
        self.use = make_label()
        self.use.setText(MESSAGES["local_ai_build_notes"])
        self.bar = QProgressBar()
        self.bar.setAccessibleName(MESSAGES["local_ai_title"])
        self.amount = make_label("caption")
        self.hint = make_label()
        self.hint.setText(MESSAGES["local_ai_keep_open"])
        self.notice = make_label("notice")

        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(title)
        layout.addWidget(self.lead)
        layout.addLayout(_column(*self.radios.values()))
        layout.addLayout(_column(self.sizes, self.about, self.tested))
        layout.addWidget(self.use)
        layout.addLayout(_column(self.bar, self.amount))
        layout.addWidget(self.hint)
        layout.addWidget(self.notice)
        layout.addStretch(1)
        layout.addLayout(self._build_buttons())

    def _build_buttons(self):
        self.other = _button("local_ai_other")
        self.download = _button("local_ai_download", "primary")
        self.try_again = _button("local_ai_try_again", "primary")
        self.cancel = _button("local_ai_cancel")
        self.cancel.setAutoDefault(False)  # Enter twice must not cancel what it just started
        self.close_button = _button("local_ai_close")
        self.ack = _button("local_ai_close", "primary")
        self.other.clicked.connect(lambda: self._act(self.vm.other_model))
        self.download.clicked.connect(lambda: self._act(self.vm.download))
        self.try_again.clicked.connect(lambda: self._act(self.vm.try_again))
        for button in (self.cancel, self.close_button, self.ack):
            button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["sm"])
        row.addWidget(self.other)
        row.addStretch(1)
        for button in (self.download, self.try_again, self.cancel, self.close_button, self.ack):
            row.addWidget(button)
        # one width, so the place Cancel was never reaches Download or Try again
        ways_out = (self.cancel, self.close_button, self.ack)
        width = max(button.sizeHint().width() for button in ways_out)
        for button in ways_out:
            button.setMinimumWidth(width)
        return row

    def showEvent(self, event):
        super().showEvent(event)
        self._focus_face()

    def eventFilter(self, watched, event):
        # Qt moves between radios by position, so only some arrows work on two stacked rows
        if event.type() == QEvent.Type.KeyPress and event.key() in ARROW_KEYS and watched in self.radios.values():
            other = next(radio for radio in self.radios.values() if radio is not watched)
            other.setFocus()
            other.click()
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        # a radio ignores Enter, and Qt would then press the default button
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(self.focusWidget(), QRadioButton):
            event.accept()
            return
        super().keyPressEvent(event)

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def reject(self):
        """Every way out: work in progress is cancelled, anything else is dismissed."""
        state = self.vm.state()
        if state is not None and not (state.kind in ("checking", "working") and self.vm.cancel()):
            self.vm.dismiss()
        super().reject()

    def _act(self, call):
        call()
        self._sync()

    def _sync(self):
        state = self.vm.state()
        if state is None:
            super().reject()
        elif state != self._shown:
            self._render(state)

    def _focus_face(self):
        getattr(self, FACES[self._kind][0]).setFocus()

    def _render(self, state):
        kind, changed = state.kind, state.kind != self._kind
        self._shown, self._kind = state, kind
        self._render_text(state)
        self._render_bar(state)
        if changed:
            self._render_buttons(state)

    def _render_text(self, state):
        kind = state.kind
        self.lead.setText(state.downloading if kind == "working" else state.message)
        self.lead.setVisible(kind != "failed")
        for name, radio in self.radios.items():
            radio.setVisible(kind == "offer" and len(state.options) > 1)
            if name == state.selected:
                radio.setChecked(True)
        for radio in self.radios.values():
            # Qt would Tab from outside the pair to its first radio, checked or not
            radio.setFocusPolicy(Qt.FocusPolicy.StrongFocus if radio.isChecked() else Qt.FocusPolicy.ClickFocus)
        self.sizes.setText(state.sizes)
        self.about.setText(state.about)
        self.sizes.setVisible(kind == "offer")
        self.about.setVisible(kind == "offer")
        self.tested.setVisible(kind in ("offer", "working"))
        self.use.setVisible(kind in ("offer", "ready"))
        self.amount.setText(state.message if kind == "working" else "")
        self.amount.setVisible(kind == "working")
        self.hint.setVisible(kind == "working")
        self.notice.setText(state.message if kind == "failed" else "")
        self.notice.setVisible(kind == "failed")

    def _render_bar(self, state):
        self.bar.setVisible(state.kind in ("checking", "working"))
        if state.progress is None:
            self.bar.setRange(0, 0)
            self.bar.setTextVisible(False)
        else:
            self.bar.setRange(0, BAR_FULL)
            self.bar.setFormat("%p%")
            self.bar.setTextVisible(True)
            self.bar.setValue(round(state.progress * BAR_FULL))

    def _render_buttons(self, state):
        kind = state.kind
        for button in (self.download, self.try_again, self.ack):
            button.setDefault(False)
        shown = {self.other: kind == "ready" and state.can_get_other, self.download: kind == "offer",
                 self.try_again: kind == "failed", self.cancel: kind in ("checking", "working"),
                 self.close_button: kind in ("offer", "failed"), self.ack: kind in ("unsupported", "ready")}
        # show the new buttons before hiding the old, so focus never lands on a button by accident
        for button, visible in sorted(shown.items(), key=lambda item: not item[1]):
            button.setVisible(visible)
        gold = FACES[kind][1]
        if gold is not None:
            getattr(self, gold).setDefault(True)
        if self.isVisible():
            self._focus_face()
