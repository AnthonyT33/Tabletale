"""The widgets the naming and Re-split dialogs share to show how many voices were found and the engine's notes."""
from math import ceil

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QScrollArea, QSizePolicy

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES

NOTES_PADDING = 16  # the box's border and the label's top and bottom padding


def make_voices_line():
    """A plain-text readout line; `show_voices` sets its text and its alert property."""
    label = make_label()
    label.setProperty("alert", False)
    return label


def show_voices(label, text, alert):
    label.setText(text)
    label.setVisible(bool(text))
    if label.property("alert") is not alert:
        label.setProperty("alert", alert)
        label.style().unpolish(label)
        label.style().polish(label)


def make_notes_box(lines):
    """A scrolling box for the engine's notes, `lines` text lines tall; the caller decides fixed or minimum."""
    label = make_label()
    label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    box = QScrollArea()
    box.setObjectName("speakerNotes")
    box.setWidgetResizable(True)
    box.setWidget(label)
    box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    box.setAccessibleName(MESSAGES["engine_notes_heading"])
    label.ensurePolished()
    box.notes_height = lines * ceil(QFontMetricsF(label.font()).lineSpacing()) + NOTES_PADDING
    return box


def show_notes(box, text):
    box.widget().setText(text)
    box.setVisible(bool(text))
