"""The editable name box and its drop-down and suggestion pop-up, shared by the naming and voice sample dialogs."""
from PySide6.QtCore import QEvent, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QCompleter, QListView


class Choices(QComboBox):
    """A drop-down that is rebuilt only when its option list changes."""

    def __init__(self, on_pick):
        super().__init__()
        self.activated.connect(on_pick)
        self._shown = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def show_options(self, options, selected):
        if options != self._shown:
            self._shown = list(options)
            self.blockSignals(True)
            self.clear()
            self.addItems(options)
            self.blockSignals(False)
        self.setCurrentIndex(selected)

    def wheelEvent(self, event):
        """Only a box with keyboard focus takes the wheel; otherwise the scrolling list under it does."""
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


FOCUS_BY_USER = (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)


class SuggestionList(QListView):
    """The suggestion pop-up, grown after Qt sizes it so the styled frame and padding never clip a row."""

    def __init__(self, completer, anchor):
        super().__init__()
        self._completer = completer
        self._anchor = anchor
        self._fitting = False
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QListView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)

    def event(self, event):
        handled = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._fit_rows()
        return handled

    def _fit_rows(self):
        if self._fitting:
            return
        rows = min(self.model().rowCount(), self._completer.maxVisibleItems())
        missing = rows * self.sizeHintForRow(0) - self.viewport().height()
        if missing <= 0:
            return
        geometry = self.geometry()
        was_above = geometry.bottom() < self._anchor.mapToGlobal(self._anchor.rect().topLeft()).y()
        geometry.setHeight(geometry.height() + missing)
        if was_above:
            geometry.moveBottom(self.geometry().bottom())
        self._fitting = True
        self.setGeometry(geometry)
        self._fitting = False


class NameBox(Choices):
    """An editable name box: its text is accepted on Enter, on leaving the box or when a suggestion is picked.

    Its items are always the view-model's options: Qt never inserts the typed text, and Enter is consumed here
    so the dialog's default button is not pressed."""

    def __init__(self, on_pick, on_type, placeholder):
        super().__init__(on_pick)
        self._placeholder = placeholder
        self._on_type = on_type
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setDuplicatesEnabled(True)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        edit = self.lineEdit()
        edit.setTextMargins(-2, 0, 0, 0)
        edit.setPlaceholderText(placeholder)
        edit.editingFinished.connect(self._accept)
        self._names = QStringListModel(self)
        completer = QCompleter(self._names, self)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._popup = SuggestionList(completer, self)
        completer.setPopup(self._popup)
        self._popup.setObjectName("nameSuggestions")
        completer.activated[str].connect(on_type)
        self.setCompleter(None)
        edit.setCompleter(completer)

    def show_options(self, options, selected):
        super().show_options(options, selected)
        text = options[selected] if options and selected >= 0 else ""
        if self.lineEdit().text() != text:
            self.lineEdit().setText(text)
        if not self.lineEdit().hasFocus():
            self.lineEdit().setCursorPosition(0)

    def show_enabled(self, enabled):
        """A box that takes no input shows no placeholder either."""
        self.setEnabled(enabled)
        self.lineEdit().setPlaceholderText(self._placeholder if enabled else "")

    def show_names(self, names):
        if names != self._names.stringList():
            self._names.setStringList(names)

    def _accept(self):
        self._on_type(self.lineEdit().text())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.lineEdit().completer().popup().hide()
            self._accept()
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in FOCUS_BY_USER:
            QTimer.singleShot(0, self.lineEdit().selectAll)
        elif event.reason() == Qt.FocusReason.ActiveWindowFocusReason:
            self.lineEdit().deselect()
            self.lineEdit().setCursorPosition(0)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.lineEdit().setCursorPosition(0)
