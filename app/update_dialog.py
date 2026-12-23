"""The update prompt: one dialog with faces for checking, offer, download, failure and what came of an update."""
import math
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QTextOption
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
                               QVBoxLayout)

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

KEY_GUARD_S = 0.5
TICK_MS = 100
HANDOVER_MS = 300
NOTES_LINES = 8
FIELD_FRAME = 14
BAR_FULL = 1000
GUARDED_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_Escape)
KEY_EVENTS = (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)

TITLES = {"offer": "update_offer_title", "downloading": "update_downloading_title",
          "handover": "update_downloading_title", "failed": "update_failed_title",
          "changelog": "changelog_title", "unfinished": "update_unfinished_title",
          "checking": "update_checking_title", "up_to_date": "update_none_title",
          "check_failed": "update_check_failed_title"}
SUB_KEYS = {"offer": "update_offer_current", "downloading": "update_offer_current",
            "handover": "update_offer_current", "failed": "update_offer_current", "changelog": "changelog_done"}
EXPLAIN_KEYS = {"offer": "update_offer_explain", "downloading": "update_offer_explain",
                "handover": "update_offer_explain", "unfinished": "update_unfinished", "up_to_date": "update_none"}
SHORT_KINDS = ("unfinished", "checking", "up_to_date", "check_failed")


def _notes_box():
    box = QPlainTextEdit()
    box.setReadOnly(True)
    box.setTabChangesFocus(True)
    box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    box.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    box.setAccessibleName(MESSAGES["update_notes_name"])
    box.ensurePolished()
    line = math.ceil(QFontMetricsF(box.font()).lineSpacing())
    box.setMinimumHeight(NOTES_LINES * line + 2 * int(box.document().documentMargin()) + FIELD_FRAME)
    return box


def _button(text, role=None):
    button = QPushButton(text)
    if role is not None:
        set_role(button, role)
    return button


class UpdateDialog(QDialog):
    """`vm` is the update view-model; `clock` is the seam for the key guard."""

    def __init__(self, vm, parent=None, clock=time.monotonic):
        super().__init__(parent)
        self.vm = vm
        self._clock = clock
        self._shown_at = None
        self._kind = None
        self._shown = None
        self._notes_text = None
        self._min_key = None
        self.setModal(True)
        self.setWindowTitle(MESSAGES["update_window_title"])

        self.title = make_label("title")
        self.sub = make_label("caption")
        self.notes = _notes_box()
        self.explain = make_label()
        self.bar = QProgressBar()
        self.amount = make_label("caption")
        self.amount.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.amount.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.notice = make_label("notice")
        self.skip = _button(MESSAGES["update_skip"])
        self.update_button = _button(MESSAGES["update_button"], "primary")
        self.later = _button(MESSAGES["update_later"])
        self.cancel = _button(MESSAGES["update_cancel"])
        self.cancel.setAutoDefault(False)
        self.ack = _button(MESSAGES["update_ok"], "primary")
        self.skip.clicked.connect(lambda: self._choose("skip"))
        self.update_button.clicked.connect(lambda: self._choose("update"))
        for button in (self.later, self.cancel, self.ack):
            button.clicked.connect(self.reject)
        self._guarded_widgets = (self.skip, self.update_button, self.later, self.cancel, self.ack, self.notes)
        for widget in self._guarded_widgets:
            widget.installEventFilter(self)

        heading = QVBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(SPACING["xs"])
        heading.addWidget(self.title)
        heading.addWidget(self.sub)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["sm"])
        row.addWidget(self.skip)
        row.addWidget(self.amount, 1)
        row.addWidget(self.update_button)
        row.addWidget(self.later)
        row.addWidget(self.cancel)
        row.addWidget(self.ack)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addLayout(heading)
        layout.addWidget(self.notes, 1)
        layout.addWidget(self.explain)
        layout.addWidget(self.bar)
        layout.addWidget(self.notice)
        layout.addStretch()
        layout.addLayout(row)

        state = vm.state()
        self._render(state)
        self._min_key = "update_short" if state.kind in SHORT_KINDS else "update"
        apply_min_size(self, self._min_key, wrap=True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._sync)
        self.timer.start(TICK_MS)

    def _guarded(self):
        return self._shown_at is not None and self._clock() - self._shown_at < KEY_GUARD_S

    def eventFilter(self, watched, event):
        if event.type() in KEY_EVENTS and event.key() in GUARDED_KEYS and self._guarded():
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if event.key() in GUARDED_KEYS and self._guarded():
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._shown_at = self._clock()
        self._focus_face()

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def reject(self):
        """Esc and the close box give each face's own answer; the handover face has none."""
        kind = self._kind
        if kind == "handover":
            return
        if kind == "offer":
            self.vm.answer("later")
        elif kind in ("checking", "downloading"):
            if not self.vm.cancel():
                self._sync()
                return
        elif kind in ("changelog", "unfinished", "up_to_date", "check_failed"):
            self.vm.dismiss()
        super().reject()

    def _choose(self, choice):
        self.vm.answer(choice)
        if choice == "skip":
            super().reject()
        else:
            self._sync()

    def _sync(self):
        state = self.vm.state()
        if state is None:
            super().reject()
        elif state != self._shown:
            self._render(state)

    def _focus_face(self):
        target = {"offer": self.update_button, "checking": self.cancel, "downloading": self.cancel,
                  "handover": self.notes}.get(self._kind, self.ack)
        target.setFocus()

    def _set_notes(self, text):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if text != self._notes_text:
            self._notes_text = text
            self.notes.setPlainText(text)

    def _render(self, state):
        kind, changed = state.kind, state.kind != self._kind
        if changed and self._kind == "checking":
            self._shown_at = self._clock()  # Update takes focus under the user's hands
        values = {"version": state.version, "current": state.current}
        self.title.setText(MESSAGES[TITLES[kind]].format(**values))
        self.sub.setText(MESSAGES[SUB_KEYS[kind]].format(**values) if kind in SUB_KEYS else "")
        self.sub.setVisible(kind in SUB_KEYS)
        self.notes.setVisible(kind not in SHORT_KINDS)
        self._set_notes(state.notes)
        self._render_text(state, values)
        self._render_bar(state)
        on_offer, working = kind == "offer", kind in ("checking", "downloading", "handover")
        ends = not (on_offer or working)
        self.update_button.setDefault(False)
        self.ack.setDefault(False)
        self.skip.setVisible(on_offer)
        self.update_button.setVisible(on_offer)
        self.later.setVisible(on_offer)
        self.cancel.setVisible(working)
        self.cancel.setEnabled(kind in ("checking", "downloading"))
        self.ack.setVisible(ends)
        self.ack.setText(MESSAGES["update_close" if kind in ("failed", "check_failed") else "update_ok"])
        self.update_button.setDefault(on_offer)
        self.ack.setDefault(ends)
        self._shown = state
        self._kind = kind
        if changed and self.isVisible():
            self._focus_face()
        if changed and kind == "handover" and state.close_app and self._shown_at is not None:
            QTimer.singleShot(HANDOVER_MS, self.accept)
        if on_offer and self._min_key == "update_short":
            self._grow()

    def _grow(self):
        """Take the offer's minimum size; a dialog that grows keeps its centre and stays on screen."""
        before = self.frameGeometry()
        self._min_key = "update"
        apply_min_size(self, self._min_key, wrap=True)
        frame = self.frameGeometry()
        if frame.size() == before.size():
            return
        frame.moveCenter(before.center())
        area = self.screen().availableGeometry()
        # the outer max wins on a screen too small for the frame, so the title bar stays reachable
        self.move(max(area.left(), min(frame.left(), area.right() - frame.width() + 1)),
                  max(area.top(), min(frame.top(), area.bottom() - frame.height() + 1)))

    def _render_text(self, state, values):
        kind = state.kind
        self.explain.setText(MESSAGES[EXPLAIN_KEYS[kind]].format(**values) if kind in EXPLAIN_KEYS else "")
        self.explain.setVisible(kind in EXPLAIN_KEYS)
        amount = state.message if kind == "downloading" else MESSAGES["update_closing"] if kind == "handover" else ""
        self.amount.setText(amount)
        failed = kind in ("failed", "check_failed")
        self.notice.setText(state.message if failed else "")
        self.notice.setVisible(failed)

    def _render_bar(self, state):
        showing = state.kind in ("checking", "downloading", "handover")
        self.bar.setVisible(showing)
        if state.kind == "handover" or state.progress is not None:
            self.bar.setRange(0, BAR_FULL)
            self.bar.setFormat("%p%")
            self.bar.setTextVisible(True)
            self.bar.setValue(BAR_FULL if state.kind == "handover" else round(state.progress * BAR_FULL))
        else:
            self.bar.setRange(0, 0)
            self.bar.setTextVisible(False)
