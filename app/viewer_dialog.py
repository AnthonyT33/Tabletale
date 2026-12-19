"""The transcript viewer dialog: a thin PySide6 view over TranscriptViewModel."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
                               QVBoxLayout)

from app.messages import MESSAGES
from app.theme_qt import apply_min_size, set_role, set_spacing


def play_clip(path):
    """Open a clip in the PC's default audio app; False when the PC could not."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class TranscriptDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.search = QLineEdit()
        self.search.setPlaceholderText(MESSAGES["viewer_search"])
        self.search.textChanged.connect(self._search)
        self.search.returnPressed.connect(self._next)
        self.previous = QPushButton(MESSAGES["viewer_previous"])
        self.previous.clicked.connect(self._previous)
        self.next = QPushButton(MESSAGES["viewer_next"])
        self.next.clicked.connect(self._next)
        self.match = QLabel()
        set_role(self.match, "caption")
        self.list = QListWidget()
        self.list.addItems(list(vm.state().lines))
        self.list.itemClicked.connect(lambda item: self._play(self.list.row(item)))
        self.empty = QLabel()
        set_role(self.empty, "empty")
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        set_role(self.notice, "notice")
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        for button in (self.previous, self.next, close):
            button.setAutoDefault(False)
            button.setDefault(False)

        bar = QHBoxLayout()
        bar.addWidget(self.search, 1)
        bar.addWidget(self.previous)
        bar.addWidget(self.next)
        bar.addWidget(self.match)
        footer = QHBoxLayout()
        footer.addWidget(self.notice, 1)
        footer.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.intro)
        layout.addLayout(bar)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty)
        layout.addLayout(footer)
        self._refresh()
        apply_min_size(self, "viewer")

    def _search(self, text):
        self.vm.set_query(text)
        self._refresh()

    def _next(self):
        self.vm.next_match()
        self._refresh()

    def _previous(self):
        self.vm.previous_match()
        self._refresh()

    def _play(self, row):
        self.vm.play(row)
        self._refresh()

    def _refresh(self):
        state = self.vm.state()
        self.setWindowTitle(state.title)
        self.intro.setText(state.intro)
        self.match.setText(state.match_text)
        self.previous.setEnabled(state.nav_enabled)
        self.next.setEnabled(state.nav_enabled)
        self.empty.setText(state.empty_text)
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
        if state.current_line >= 0:
            self.list.setCurrentRow(state.current_line)
            self.list.scrollToItem(self.list.item(state.current_line))
