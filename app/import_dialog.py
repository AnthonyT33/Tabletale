"""The Import recording dialog: a thin PySide6 view over ImportViewModel."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidgetItem, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout)

from app.encyclopedia_delegate import KIND_ROLE
from app.encyclopedia_panel import make_label, make_list
from app.home_panel import HomeDelegate
from app.import_vm import BAR_FULL, import_filter
from app.messages import MESSAGES
from app.theme import SPACING
from app.theme_qt import apply_min_size, set_role, set_spacing

TICK_MS = 100
LIST_MIN_HEIGHT = 76  # two rows


def native_picker(parent, title, directory, name_filter):
    """The native multi-file picker; returns the chosen paths."""
    return QFileDialog.getOpenFileNames(parent, title, directory, name_filter)[0]


def _button(text):
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.setDefault(False)
    return button


class ImportDialog(QDialog):
    """`pick_files(parent, title, directory, filter)` returns a list of paths; it is a seam for tests."""

    def __init__(self, vm, parent=None, *, pick_files=native_picker):
        super().__init__(parent)
        self.vm = vm
        self._pick_files = pick_files
        self._running = False
        self.setWindowTitle(MESSAGES["import_title"])
        self.intro = make_label()
        self.choose = _button(MESSAGES["import_choose"])
        self.choose.clicked.connect(self._choose)
        self.drop_hint = make_label("caption")
        self.drop_hint.setText(MESSAGES["import_drop_hint"])
        self.drop_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.files = make_list(HomeDelegate)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.files.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.files.setMinimumHeight(LIST_MIN_HEIGHT)
        self.name = QLineEdit()
        self.name.setAcceptDrops(False)
        self.name.textEdited.connect(self.vm.set_name)
        name_label = QLabel(MESSAGES["import_name_label"])
        name_label.setBuddy(self.name)
        self.start_time = QLineEdit()
        self.start_time.setAcceptDrops(False)
        self.start_time.textEdited.connect(self.vm.set_start)
        start_label = QLabel(MESSAGES["import_start_label"])
        start_label.setBuddy(self.start_time)
        self.start_note = make_label("caption")
        for label in (start_label, name_label):
            label.ensurePolished()
        column = max(start_label.sizeHint().width(), name_label.sizeHint().width())
        start_label.setMinimumWidth(column)
        name_label.setMinimumWidth(column)
        self.bar = QProgressBar()
        self.bar.setRange(0, BAR_FULL)
        self.notice = make_label("notice")
        self.start = QPushButton(MESSAGES["import_start"])
        set_role(self.start, "primary")
        self.start.setDefault(True)
        self.start.clicked.connect(self._start)
        self.cancel = _button("Cancel")
        self.cancel.clicked.connect(self._cancel)

        chooser = QHBoxLayout()
        set_spacing(chooser, gap="md")
        chooser.addWidget(self.choose, 0)
        chooser.addWidget(self.drop_hint, 1)
        timing = QHBoxLayout()
        set_spacing(timing, gap="sm")
        timing.addWidget(start_label, 0)
        timing.addWidget(self.start_time, 1)
        starting = QVBoxLayout()
        starting.setContentsMargins(0, 0, 0, 0)
        starting.setSpacing(SPACING["xs"])
        starting.addLayout(timing)
        starting.addWidget(self.start_note)
        naming = QHBoxLayout()
        set_spacing(naming, gap="sm")
        naming.addWidget(name_label, 0)
        naming.addWidget(self.name, 1)
        footer = QHBoxLayout()
        set_spacing(footer, gap="sm")
        footer.addStretch(1)
        footer.addWidget(self.start)
        footer.addWidget(self.cancel)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.intro)
        layout.addLayout(chooser)
        layout.addWidget(self.files, 1)
        layout.addLayout(starting)
        layout.addLayout(naming)
        layout.addWidget(self.bar)
        layout.addWidget(self.notice)
        layout.addLayout(footer)
        for first, second in ((self.choose, self.files), (self.files, self.start_time), (self.start_time, self.name),
                              (self.name, self.start),
                              (self.start, self.cancel)):
            self.setTabOrder(first, second)
        self.choose.setFocus()
        apply_min_size(self, "import", wrap=True)
        self.setAcceptDrops(True)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._tick()

    def _choose(self):
        self.vm.choose_files(self._pick_files(self, MESSAGES["import_title"], "", import_filter()))
        self._tick()

    def _takes(self, event):
        """Only local files, only while Choose files is enabled, and only as a copy (never a move)."""
        urls = event.mimeData().urls()
        return (self.choose.isEnabled() and bool(urls) and all(url.isLocalFile() for url in urls)
                and bool(event.possibleActions() & Qt.DropAction.CopyAction))

    def _accept_copy(self, event):
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragEnterEvent(self, event):
        if self._takes(event):
            self._accept_copy(event)
        else:
            event.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        if not self._takes(event):
            event.ignore()
            return
        self._accept_copy(event)
        self.vm.choose_files([url.toLocalFile() for url in event.mimeData().urls()])
        self._tick()

    def _start(self):
        self.vm.start()
        self._tick()

    def _cancel(self):
        if self._running:
            self.vm.cancel(time.monotonic())
            self._tick()
        else:
            self.reject()

    def reject(self):
        if self.vm.request_close():
            super().reject()
        else:
            self._tick()

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def _tick(self):
        state = self.vm.tick(time.monotonic())
        self._running = state.running
        self.intro.setText(state.intro)
        self._show_files(state.files)
        if self.name.text() != state.name:
            self.name.setText(state.name)
        if self.start_time.text() != state.start:
            self.start_time.setText(state.start)
        if self.start_time.placeholderText() != state.start_hint:
            self.start_time.setPlaceholderText(state.start_hint)
            self.start_time.setAccessibleDescription(state.start_hint)
        self.start_time.setEnabled(state.start_enabled)
        self.start_note.setText(state.start_note)
        self.start_note.setVisible(bool(state.start_note))
        self.choose.setEnabled(state.choose_enabled)
        self.drop_hint.setEnabled(state.choose_enabled)
        self.name.setEnabled(state.name_enabled)
        self.start.setEnabled(state.import_enabled)
        self.cancel.setEnabled(state.cancel_enabled)
        busy = state.running and state.progress is None
        self.bar.setRange(0, 0 if busy else BAR_FULL)
        self.bar.setValue(state.progress or 0)
        self.bar.setTextVisible(state.running and not busy)
        self.notice.setText(state.status)
        self.notice.setVisible(bool(state.status))
        if state.close_now:
            self.accept()

    def _show_files(self, names):
        shown = list(names) or [MESSAGES["import_no_files"]]
        current = [self.files.item(i).text() for i in range(self.files.count())]
        if current == shown:
            return
        self.files.clear()
        for text in shown:
            item = QListWidgetItem(text)
            if not names:
                item.setData(KIND_ROLE, "note")
            self.files.addItem(item)
