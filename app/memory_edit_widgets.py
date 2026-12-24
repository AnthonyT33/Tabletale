"""What the memory editing dialogs share: their frame, text boxes and close question."""
import re
from math import ceil

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QTextOption
from PySide6.QtWidgets import QDialog, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from app.memory_review_widgets import breakable, button, label, no_widening
from app.messages import MESSAGES
from app.notes_widgets import BOX_FRAME, MultiLineBox
from app.theme import MIN_SIZES
from app.theme_qt import apply_min_size, set_spacing

TICK_MS = 100
ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
LONG_WORD = re.compile(r"\S{32,}")  # wider than this and a word can run past a dialog's edge
UNBROKEN_RUN = re.compile(r"[^\u200b]{32}(?=[^\u200b])")


def wrappable(text):
    """Let only the long words wrap, at path separators where they have them."""
    return LONG_WORD.sub(lambda word: UNBROKEN_RUN.sub("\\g<0>\u200b", breakable(word[0])), text)


def lines_high(box, lines):
    """The height at which `box` shows `lines` whole lines."""
    box.ensurePolished()
    line = ceil(QFontMetricsF(box.font()).lineSpacing())
    return lines * line + 2 * ceil(box.document().documentMargin()) + BOX_FRAME


def text_box(lines):
    box = MultiLineBox()
    box.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    box.setMinimumHeight(lines_high(box, lines))
    return box


def length_line():
    line = label(role="caption")
    line.setProperty("alert", False)  # set before the first polish, or a later restyle gets no padding
    return line


def show_length(line, text, over):
    line.setText(text)
    if line.property("alert") != over:
        line.setProperty("alert", over)
        line.setStyle(line.style())
        line.setStyle(None)


def show_rows(widget, texts):
    """Change the rows' text in place, so the list neither scrolls nor loses its place."""
    widget.blockSignals(True)
    while widget.count() > len(texts):
        widget.takeItem(widget.count() - 1)
    for row, text in enumerate(texts):
        if row == widget.count():
            widget.addItem(text)
        elif widget.item(row).text() != text:
            widget.item(row).setText(text)
    widget.blockSignals(False)


def set_box_text(box, text):
    """Put another subject's text in `box`, which also drops the old one's undo history."""
    box.blockSignals(True)
    box.setPlainText(text)
    box.blockSignals(False)


def enable(widget, on, focused, fallback):
    """Enable or disable, moving focus away first: Qt would pass it to whatever comes next."""
    if not on and focused is widget:
        fallback.setFocus()
    widget.setEnabled(on)


def chain_focus(*widgets):
    for before, after in zip(widgets, widgets[1:]):
        QWidget.setTabOrder(before, after)


def ask_to_delete(parent, question, yes_key):
    """True when the owner confirms; keeping is the default and what Esc does."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(parent.windowTitle())
    box.setText(wrappable(question))
    yes = box.addButton(MESSAGES[yes_key], QMessageBox.ButtonRole.DestructiveRole)
    yes.setAutoDefault(False)
    keep = box.addButton(MESSAGES["memory_edit_delete_no"], QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(keep)
    box.setEscapeButton(keep)
    box.exec()
    confirmed = box.clickedButton() is yes
    box.deleteLater()
    return confirmed


class EditDialog(QDialog):
    """A dialog over a view-model whose state has a title, message, busy_note, notice and dirty.

    A subclass puts its widgets in `body` from `_build`, which returns the footer buttons that go before
    Close, and shows the state in `_show`.
    """

    def __init__(self, vm, size_key, parent=None):
        super().__init__(parent)
        self.vm = vm
        self._shown = None
        self.setModal(True)
        self.message = no_widening(label(role="notice"))
        self.busy = no_widening(label())
        self.busy.setProperty("alert", True)
        self.notice = no_widening(label(role="notice"))
        self.close_button = button("local_ai_close", self.reject)
        self.body = QWidget()
        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addWidget(self.notice, 1)
        footer.addStretch(0)
        for way_out in (*self._build(self.body), self.close_button):
            footer.addWidget(way_out)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.message)
        layout.addStretch(0)
        layout.addWidget(self.body, 1)
        layout.addWidget(self.busy)
        layout.addLayout(footer)
        self.resize(*MIN_SIZES[size_key])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._sync()
        apply_min_size(self, size_key, wrap=True)
        self._focus_first()

    def _tick(self):
        self.vm.tick()
        self._sync()

    def _act(self, call):
        call()
        self._sync()

    def _sync(self):
        state = self.vm.state()
        if state == self._shown:
            return
        previous, self._shown = self._shown, state
        focused = self.focusWidget()
        self.setWindowTitle(state.title)
        for shown, text in ((self.message, state.message), (self.busy, state.busy_note),
                            (self.notice, state.notice)):
            shown.setText(breakable(text))
            shown.setVisible(bool(text))
        self.body.setVisible(not state.message)
        self._show(state, previous, focused)

    def reject(self):
        """Esc, Close and the title bar's X all come here."""
        if self._shown.dirty and not self._close_anyway():
            return
        super().reject()

    def _close_anyway(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.NoIcon)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setWindowTitle(self.windowTitle())
        box.setText(MESSAGES["memory_edit_close_question"])
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setEscapeButton(QMessageBox.StandardButton.No)
        answer = box.exec()
        box.deleteLater()
        return answer == QMessageBox.StandardButton.Yes

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
        elif event.key() in ENTER_KEYS:
            event.accept()  # Enter must never save, delete or close
        else:
            super().keyPressEvent(event)
