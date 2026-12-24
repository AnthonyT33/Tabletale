"""The widgets and small builders shared by the dialogs that work on the campaign memory."""
from contextlib import contextmanager

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QLineEdit, QPushButton, QRadioButton, QSizePolicy, QStyle,
                               QStyleOptionButton, QVBoxLayout, QWidget)

from app.encyclopedia_panel import make_label, make_list
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import set_role


@contextmanager
def waiting():
    """The wait cursor for as long as the block runs."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def label(key=None, role=None):
    made = make_label(role)
    if key is not None:
        made.setText(MESSAGES[key])
    return made


def no_widening(widget):
    """Let a long name be clipped rather than widen the dialog; the height still follows the width."""
    policy = widget.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    widget.setSizePolicy(policy)
    return widget


def breakable(path_text):
    # Qt breaks no line at a path separator: without these a long path is one word that widens the dialog.
    return path_text.replace("\\", "\\\u200b").replace("/", "/\u200b")


def button(key, on_click=None, role=None):
    made = QPushButton(MESSAGES[key])
    made.setAutoDefault(False)  # Enter must never press anything here
    if role is not None:
        set_role(made, role)
    if on_click is not None:
        made.clicked.connect(lambda _=False: on_click())
    return made


def column(margins=(0, 0, 0, 0), spacing=0):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return widget, layout


class OnceButton(QPushButton):
    """A double-click counts once, so it can't also answer the next suggestion unread."""

    def mouseDoubleClickEvent(self, event):
        event.accept()


class NameRadio(QRadioButton):
    """A choice whose label is cut in the middle to fit, so the ending that tells two entries apart stays."""

    def __init__(self):
        super().__init__()
        self._full = ""
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.setSizePolicy(policy)

    def set_label(self, full):
        self._full = full
        self.setAccessibleName(full)
        self._cut()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._cut()

    def _cut(self):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        room = self.style().subElementRect(QStyle.SubElement.SE_RadioButtonContents, option, self).width()
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, room)
        self.setText(shown.replace("&", "&&"))  # Qt would eat a single one as a shortcut mark


def check_radio(radio, on):
    radio.setChecked(on)
    # Qt would Tab from outside the group to its first radio, checked or not
    radio.setFocusPolicy(Qt.FocusPolicy.StrongFocus if on else Qt.FocusPolicy.ClickFocus)


def step_radio(radios, watched, key):
    """Move to and pick the radio before or after `watched`, wrapping round; hidden ones are passed over."""
    shown = [radio for radio in radios if not radio.isHidden()]
    step = -1 if key in (Qt.Key.Key_Up, Qt.Key.Key_Left) else 1
    other = shown[(shown.index(watched) + step) % len(shown)]
    other.setFocus()
    other.click()


class EntryColumn:
    """One side of Merge two entries: a filter over a list of entries, and the line naming the pick."""

    def __init__(self, key, on_pick):
        self._on_pick = on_pick
        self._labels = ()
        self.widget, layout = column()
        title = label(key)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(MESSAGES["memory_review_filter"])
        title.setBuddy(self.filter)
        self.list = make_list()
        self.list.setAccessibleName(MESSAGES[key])
        self.instead = label(role="empty")
        self.instead.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.picked = no_widening(label(role="caption"))
        self.picked.ensurePolished()
        self.picked.setMinimumHeight(self.picked.fontMetrics().height())
        layout.addWidget(title)
        layout.addSpacing(SPACING["xs"])
        layout.addWidget(self.filter)
        layout.addSpacing(SPACING["sm"])
        layout.addWidget(self.list, 1)
        layout.addWidget(self.instead, 1)
        layout.addSpacing(SPACING["xs"])
        layout.addWidget(self.picked)
        self._reason = ""
        self.filter.textChanged.connect(lambda _: self._apply_filter())
        self.list.itemSelectionChanged.connect(self._selection_changed)

    def show_entries(self, labels, selected, reason=""):
        """`reason` is why there is nothing to pick from, shown in place of the list."""
        self._reason = reason
        self.filter.setEnabled(not reason)
        self.list.blockSignals(True)
        if labels != self._labels:
            self._labels = labels
            self.list.clear()
            self.list.addItems(list(labels))
        if selected < 0:
            self.list.clearSelection()
        else:
            self.list.setCurrentRow(selected)
        self.list.blockSignals(False)
        self.picked.setText(MESSAGES["memory_review_picked"].format(entry=labels[selected])
                            if selected >= 0 else "")
        self._apply_filter()

    def pick_top(self):
        """Pick the first row the filter shows and move to the list."""
        row = next((i for i in range(self.list.count()) if not self.list.item(i).isHidden()), None)
        if row is None or self._reason:
            return
        self.list.setCurrentRow(row)
        self.list.setFocus()
        self._on_pick(row)

    def _apply_filter(self):
        typed = self.filter.text().strip().casefold()
        found = False
        for row, text in enumerate(self._labels):
            match = typed in text.casefold()
            self.list.item(row).setHidden(not match)
            found = found or match
        nothing = self._reason or ("" if found or not typed else MESSAGES["encyclopedia_no_results"])
        self.instead.setText(nothing)
        self.instead.setVisible(bool(nothing))
        self.list.setVisible(not nothing)

    def _selection_changed(self):
        chosen = self.list.selectedItems()
        if chosen:
            self._on_pick(self.list.row(chosen[0]))
