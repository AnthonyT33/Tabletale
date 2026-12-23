"""The multi-line editor, the shortened label and the session notes group that the notes screens share."""
from math import ceil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QVBoxLayout

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme_qt import set_spacing

BOX_FRAME = 14  # the field rule's padding and border, top and bottom together


class ElidedLabel(QLabel):
    """A label that never wraps: a line too long for it ends in "…", and the full text is then on hover."""

    def __init__(self):
        super().__init__()
        self._full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        self.setSizePolicy(policy)

    def setText(self, text):
        self._full = text
        self.setAccessibleName(text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        metrics, width = self.fontMetrics(), self.contentsRect().width()
        lines = self._full.split("\n")
        shown = [metrics.elidedText(line, Qt.TextElideMode.ElideRight, width) for line in lines]
        super().setText("\n".join(shown))
        self.setToolTip(self._full if shown != lines else "")


class MultiLineBox(QPlainTextEdit):
    """A text box that Tab leaves, and that says when it loses focus."""

    left = Signal()

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.left.emit()


class NotesGroup:
    """A title with the saved state at its right, the notes box, and what the notes are for; add `layout`."""

    def __init__(self, title, purpose, document_margin=4):
        self.box = MultiLineBox()
        self.box.setAccessibleDescription(purpose)
        self.box.document().setDocumentMargin(document_margin)
        self.box.ensurePolished()
        # Replaces Qt's larger built-in minimum, so the box can shrink to one whole line and no further.
        line = ceil(QFontMetricsF(self.box.font()).lineSpacing())
        self.box.setMinimumHeight(line + 2 * document_margin + BOX_FRAME)
        self.title = ElidedLabel()
        self.title.setText(title)
        self.title.setBuddy(self.box)
        self.status = make_label("caption", wrap=False)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.status.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        # Set before the first polish: a later restyle of a label does not add the padding this rule asks for.
        self.status.setProperty("alert", False)
        explanation = make_label("caption")
        explanation.setText(purpose)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        set_spacing(header, gap="sm")
        header.addWidget(self.title, 1)
        header.addWidget(self.status)
        self.layout = QVBoxLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(self.layout, gap="xs")
        self.layout.addLayout(header)
        self.layout.addWidget(self.box, 1)
        self.layout.addWidget(explanation)

    def show_status(self, text):
        alert = text == MESSAGES["notes_not_saved"]
        if self.status.property("alert") is not alert:
            self.status.setProperty("alert", alert)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
        self.status.setText(text)
