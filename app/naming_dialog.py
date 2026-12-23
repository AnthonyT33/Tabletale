"""The naming dialog: a thin PySide6 view over NamingViewModel."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app.messages import MESSAGES
from app.name_box import NameBox
from app.resplit_dialog import ResplitDialog
from app.theme_qt import apply_min_size, set_role, set_spacing
from app.voice_widgets import make_notes_box, make_voices_line, show_notes, show_voices
from core.voice_clips import CLIPS_PER_VOICE


PLAY_POLL_MS = 100
NOTES_LINES = 3


def _labelled(text, box):
    """A caption label that is the box's buddy and accessible name, and the row holding both."""
    label = QLabel(text)
    set_role(label, "caption")
    label.setBuddy(box)
    box.setAccessibleName(text)
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    set_spacing(row, gap="sm")
    row.addWidget(label, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(box, 1)
    return label, row


def _same_width(widgets, measure):
    """Give every widget the largest width `measure` finds, so rows line up and a changing text never moves them."""
    for widget in widgets:
        widget.ensurePolished()
    width = max(measure(widget) for widget in widgets)
    for widget in widgets:
        widget.setMinimumWidth(width)


def _fit_widest(widget, texts):
    """Set the minimum width to what the widest of `texts` needs, keeping the text shown."""
    widget.ensurePolished()
    shown = widget.text()
    widest = 0
    for text in texts:
        widget.setText(text)
        widest = max(widest, widget.sizeHint().width())
    widget.setMinimumWidth(widest)
    widget.setText(shown)


def _clip_caption():
    """The clip-position label, as wide as the widest "Clip n of m", so a changing text never moves Play."""
    label = QLabel()
    set_role(label, "caption")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
    label.ensurePolished()
    widest = 0
    for count in range(1, CLIPS_PER_VOICE + 1):
        for number in range(1, count + 1):
            label.setText(MESSAGES["naming_clip_position"].format(number=number, count=count))
            widest = max(widest, label.sizeHint().width())
    label.setMinimumWidth(widest)
    label.clear()
    return label


class _Card(QFrame):
    def __init__(self, index, on_choice, on_type, on_play, on_character=None, on_type_character=None):
        """Without `on_character` the card has no character row."""
        super().__init__()
        set_role(self, "card")
        self.title = QLabel()
        set_role(self.title, "heading")
        self.talk = QLabel()
        set_role(self.talk, "caption")
        self.match = QLabel()
        set_role(self.match, "caption")
        self.match.setTextFormat(Qt.TextFormat.PlainText)
        self.match.setWordWrap(True)
        self.play = QPushButton(MESSAGES["naming_play"])
        self.play.clicked.connect(lambda: on_play(index))
        _fit_widest(self.play, (MESSAGES["naming_play"], MESSAGES["naming_stop"]))
        self.choice = NameBox(lambda k: on_choice(index, k), lambda text: on_type(index, text),
                               MESSAGES["naming_name_placeholder"])
        self.choice_label, choice_row = _labelled(MESSAGES["naming_player_label"], self.choice)
        self.character = None
        if on_character is None:
            _fit_widest(self.choice_label,
                        (MESSAGES["naming_player_label"], MESSAGES["naming_character_label"]))
        else:
            self.character = NameBox(lambda k: on_character(index, k), lambda text: on_type_character(index, text),
                                     MESSAGES["naming_character_placeholder"])
            self.character_label, character_row = _labelled(MESSAGES["naming_character_label"], self.character)
            _same_width((self.choice_label, self.character_label), lambda label: label.sizeHint().width())
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.clip_position = _clip_caption()
        head = QHBoxLayout()
        set_spacing(head, gap="sm")
        head.addWidget(self.title, 1)
        head.addWidget(self.clip_position)
        head.addWidget(self.play)
        layout = QVBoxLayout(self)
        set_spacing(layout, "lg", "sm")
        layout.addLayout(head)
        layout.addWidget(self.talk)
        layout.addWidget(self.match)
        layout.addLayout(choice_row)
        if self.character is not None:
            layout.addLayout(character_row)
        layout.addWidget(self.hint)

    def show_play(self, card):
        """What a clip ending or stopping changes: the Play text and the clip position."""
        self.play.setText(card.play_text)
        self.clip_position.setText(card.clip_text)
        self.clip_position.setVisible(card.clip_text != "")
        self.play.setAccessibleDescription(card.clip_text)

    def show_state(self, card, names):
        self.title.setText(card.title)
        self.talk.setText(card.talk)
        self.match.setText(card.match)
        self.play.setEnabled(card.clip_available)
        self.show_play(card)
        self.choice.show_names(names)
        self.choice.show_options(card.options, card.selected)
        if self.character is not None:
            self.character.show_enabled(card.character_enabled)
            self.character_label.setEnabled(card.character_enabled)
            self.character.show_names(card.character_names)
            self.character.show_options(card.character_options, card.character_selected)
        self.hint.setText(card.hint)
        self.hint.setVisible(card.hint != "")


class NamingDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self._asking = False
        self._closing = False
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.voices = make_voices_line()
        self.engine_notes = make_notes_box(NOTES_LINES)
        self.engine_notes.setFixedHeight(self.engine_notes.notes_height)
        self.sample = make_voices_line()
        self.sample.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.split = make_voices_line()
        self.split.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.split.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.split_button = QPushButton(MESSAGES["naming_split_button"])
        self.split_button.clicked.connect(self._split)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        set_role(self.notice, "notice")
        state = vm.state()
        self.cards = [_Card(i, self._choose, self._type, self._play, self._choose_character, self._type_character)
                      for i in range(len(state.cards))]
        self.mic_card = None if state.mic is None else self._make_mic_card()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._card_column())
        save = QPushButton("Save")
        set_role(save, "primary")
        save.clicked.connect(self._save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.intro)
        layout.addWidget(self.voices)
        layout.addWidget(self.engine_notes)
        layout.addWidget(self.sample)
        layout.addLayout(self._split_row())
        layout.addWidget(scroll, 1)
        layout.addWidget(self.notice)
        layout.addLayout(buttons)
        self.setTabOrder(self.engine_notes, self.split_button)
        self._refresh()
        apply_min_size(self, "naming")
        first = self.mic_card or next(iter(self.cards), None)
        if first is not None:
            first.choice.setFocus()
        self.timer = QTimer(self)
        self.timer.setInterval(PLAY_POLL_MS)
        self.timer.timeout.connect(self._poll_play)
        self.timer.start()

    def _make_mic_card(self):
        """The microphone's card: no character row, and its standing note also describes its box."""
        card = _Card(0, lambda _, k: self._choose_mic(k), lambda _, text: self._type_mic(text),
                     lambda _: self._play_mic())
        set_role(card.hint, "caption")
        card.hint.setTextFormat(Qt.TextFormat.PlainText)
        card.choice.setAccessibleDescription(MESSAGES["naming_mic_note"])
        return card

    def _card_column(self):
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 0, 0)
        set_spacing(column, gap="md")
        if self.mic_card is not None:
            column.addWidget(self.mic_card)
        for card in self.cards:
            column.addWidget(card)
        column.addStretch(1)
        return inner

    def _paired(self, state):
        """Each card widget with what it shows."""
        mic = [] if self.mic_card is None else [(self.mic_card, state.mic)]
        return [*mic, *zip(self.cards, state.cards)]

    def _split_row(self):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        set_spacing(row, gap="md")
        row.addWidget(self.split, 1)
        row.addWidget(self.split_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _split(self):
        """Open Re-split on top of this dialog; confirming it closes this one, cancelling leaves it as it was."""
        resplitting = self.vm.open_split()
        if resplitting is None:
            return
        self._asking = True
        try:
            ResplitDialog(resplitting, self).exec()
        finally:
            self._asking = False
        self._refresh()
        self.split_button.setFocus()

    def _choose(self, index, option):
        self.vm.choose(index, option)
        self._refresh()

    def _typed(self, accept, *args):
        """Accept typed text; ignored while a question is being asked or the dialog is closing.

        Closing is tracked with a flag because the focus-out fired by the close itself arrives while the dialog is still visible."""
        if self._asking or self._closing or not self.isVisible():
            return
        accept(*args)
        self._refresh()

    def _type(self, index, text):
        self._typed(self.vm.type_name, index, text)

    def _type_character(self, index, text):
        self._typed(self.vm.type_character, index, text)

    def _type_mic(self, text):
        self._typed(self.vm.type_mic, text)

    def _choose_mic(self, option):
        self.vm.choose_mic(option)
        self._refresh()

    def _play_mic(self):
        self.vm.play_mic()
        self._refresh()

    def _choose_character(self, index, option):
        self.vm.choose_character(index, option)
        self._refresh()

    def _poll_play(self):
        """Only the Play buttons change when a clip ends: a full refresh would overwrite what is being typed."""
        if self.vm.tick():
            for card, shown in self._paired(self.vm.state()):
                card.show_play(shown)

    def _play(self, index):
        self.vm.play(index)
        self._refresh()

    def _save(self):
        self.vm.request_save()
        self._refresh()

    def done(self, result):
        self._closing = True
        self.timer.stop()
        super().done(result)
        self.vm.close()

    def reject(self):
        if self.vm.request_close():
            super().reject()
        else:
            self._refresh()

    def _refresh(self):
        """Show the view-model's state, then answer whichever question it is asking."""
        state = self.vm.state()
        self.setWindowTitle(state.title)
        self.intro.setText(state.intro)
        show_voices(self.voices, state.voices, state.voices_alert)
        show_notes(self.engine_notes, state.engine_notes)
        show_voices(self.sample, state.sample, state.sample_alert)
        show_voices(self.split, state.split, True)
        self.split_button.setVisible(state.split_offered)
        self.split_button.setAccessibleDescription(state.split)
        self.notice.setText(state.notice)
        self.notice.setVisible(bool(state.notice))
        for card, shown in self._paired(state):
            card.show_state(shown, state.names)
        if state.finished:
            self.accept()
        elif state.modal is not None:
            self._asking = True
            try:
                self._ask(state)
            finally:
                self._asking = False

    def _ask(self, state):
        if state.modal == "new_name":
            text, ok = QInputDialog.getText(self, state.title, state.modal_text)
            self.vm.answer_new_name(text if ok else None)
        else:
            box = QMessageBox(self)
            box.setText(state.modal_text)
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            yes = box.exec() == QMessageBox.StandardButton.Yes
            if state.modal == "save_confirm":
                self.vm.answer_save(yes)
            elif self.vm.answer_discard(yes):
                super().reject()
                return
        self._refresh()
