"""The campaign page's widgets: a thin PySide6 view over the campaign fields of the wizard state."""
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF, QTextOption
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
                               QWidget)

from app.encyclopedia_panel import make_label
from app.messages import MESSAGES
from app.theme_qt import set_role, set_spacing

GLOSSARY_LINES = 3
FIELD_FRAME = 14  # 1 px border + 6 px padding, top and bottom


def _group(label_text, field, hint=None):
    """A label (the field's buddy) above its field, with an optional hint under it, 4 px apart."""
    group = QVBoxLayout()
    group.setContentsMargins(0, 0, 0, 0)
    set_spacing(group, gap="xs")
    label = QLabel(label_text)
    label.setBuddy(field)
    group.addWidget(label)
    group.addWidget(field)
    if hint is not None:
        group.addWidget(hint)
    return group


def _names_box():
    box = QPlainTextEdit()
    box.setTabChangesFocus(True)
    box.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    box.ensurePolished()
    line = math.ceil(QFontMetricsF(box.font()).lineSpacing())
    box.setFixedHeight(GLOSSARY_LINES * line + 2 * int(box.document().documentMargin()) + FIELD_FRAME)
    return box


class CampaignPanel(QWidget):
    def __init__(self, vm):
        super().__init__()
        self.vm = vm
        self._rows = []
        self.name = QLineEdit()
        self.name.textEdited.connect(self.vm.set_campaign_name)
        self.add = QPushButton("Add player")
        self.add.clicked.connect(self.vm.add_player)
        self.on_call = QLineEdit()
        self.on_call.textEdited.connect(self.vm.set_on_call)
        self.glossary = _names_box()
        self.glossary.textChanged.connect(lambda: self.vm.set_glossary(self.glossary.toPlainText()))
        self.glossary_hint = make_label("caption")
        self.glossary_hint.setText(MESSAGES["campaign_glossary_hint"])
        self.glossary.setAccessibleDescription(MESSAGES["campaign_glossary_hint"])
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        set_role(self.notice, "notice")
        self.player_box = QVBoxLayout()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        set_spacing(layout, gap="compact")
        layout.addLayout(_group("Campaign name", self.name))
        layout.addLayout(self.player_box)
        layout.addWidget(self.add)
        layout.addLayout(_group("Other people on the voice call (not counting you)", self.on_call))
        layout.addLayout(_group(MESSAGES["campaign_glossary_label"], self.glossary, self.glossary_hint))
        layout.addWidget(self.notice)

    def _add_row(self, i):
        player, character = QLineEdit(), QLineEdit()
        player.setPlaceholderText("Player")
        character.setPlaceholderText("Character")
        remove = QPushButton("Remove")

        def edited(_text=""):
            self.vm.set_player(i, player.text(), character.text())

        player.textEdited.connect(edited)
        character.textEdited.connect(edited)
        remove.clicked.connect(lambda _checked=False: self.vm.remove_player(i))
        row = QHBoxLayout()
        for widget in (player, character, remove):
            row.addWidget(widget)
        self.player_box.addLayout(row)
        self._rows.append((row, player, character, remove))

    def _drop_row(self):
        row, *widgets = self._rows.pop()
        for widget in widgets:
            widget.deleteLater()
        self.player_box.removeItem(row)
        row.deleteLater()

    @staticmethod
    def _set_text(edit, text):
        if edit.text() != text:
            edit.setText(text)

    def _set_glossary(self, text):
        if self.glossary.toPlainText() != text:
            self.glossary.blockSignals(True)
            self.glossary.setPlainText(text)
            self.glossary.blockSignals(False)

    def render(self, state):
        while len(self._rows) > len(state.players):
            self._drop_row()
        while len(self._rows) < len(state.players):
            self._add_row(len(self._rows))
        self._set_text(self.name, state.campaign_name)
        for (_row, player, character, remove), (who, role) in zip(self._rows, state.players):
            self._set_text(player, who)
            self._set_text(character, role)
            for widget in (player, character, remove):
                widget.setEnabled(state.campaign_enabled)
        self._set_text(self.on_call, state.on_call)
        self._set_glossary(state.glossary)
        for widget in (self.name, self.add, self.on_call, self.glossary):
            widget.setEnabled(state.campaign_enabled)
        self.notice.setText(state.campaign_notice)
        self.notice.setVisible(bool(state.campaign_notice))
