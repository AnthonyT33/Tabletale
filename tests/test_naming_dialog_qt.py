import time

import pytest
from naming_fakes import NamingRig, message, option
from qt_fakes import qt_application
from voice_fakes import cc_rig

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qt_app():
    app = qt_application()
    style, sheet, palette = app.style().objectName(), app.styleSheet(), app.palette()
    from app.theme_qt import apply_theme
    apply_theme(app)
    yield app
    app.setStyle(style)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


class Answerer:
    """Presses Yes or No on any question box that opens, after `hold` ms, and records every box it saw."""

    def __init__(self, answer="no", hold=0):
        from PySide6.QtCore import QTimer
        self.answer = answer
        self.hold = hold
        self.asked = []
        self.on_first = None
        self._seen = None
        self._since = 0.0
        self.timer = QTimer()
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self):
        from PySide6.QtWidgets import QApplication
        box = QApplication.activeModalWidget()
        if box is None:
            return
        if box is not self._seen:
            self._seen = box
            self._since = time.monotonic()
            self.asked.append(type(box).__name__)
            if len(self.asked) > 1:
                self._press(box)
            elif self.on_first is not None:
                self.on_first()
        elif len(self.asked) == 1 and (time.monotonic() - self._since) * 1000 >= self.hold:
            self._press(box)

    def _press(self, box):
        from PySide6.QtWidgets import QMessageBox
        if isinstance(box, QMessageBox):
            which = QMessageBox.StandardButton.Yes if self.answer == "yes" else QMessageBox.StandardButton.No
            box.button(which).click()
        else:
            box.reject()


@pytest.fixture
def make(qt_app):
    from PySide6.QtTest import QTest

    from app.naming_dialog import NamingDialog
    made = []

    def build(rig):
        vm = rig.vm()
        dialog = NamingDialog(vm)
        answerer = Answerer()
        made.append((dialog, answerer))
        dialog.resize(600, 520)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return vm, dialog, answerer

    yield build
    for dialog, answerer in made:
        answerer.timer.stop()
        dialog.done(0)


def boxes(dialog, key):
    from PySide6.QtWidgets import QComboBox
    return [c for c in dialog.findChildren(QComboBox) if c.accessibleName() == message(key)]


def players(dialog):
    return boxes(dialog, "naming_player_label")


def characters(dialog):
    return boxes(dialog, "naming_character_label")


def play_buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return [b for b in dialog.findChildren(QPushButton)
            if b.text() in (message("naming_play"), message("naming_stop"))]


def button(dialog, text):
    from PySide6.QtWidgets import QPushButton
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == text)


def label_texts(dialog, text):
    from PySide6.QtWidgets import QLabel
    return [label for label in dialog.findChildren(QLabel) if label.text() == text]


def scroll_area(dialog):
    from PySide6.QtWidgets import QScrollArea
    return next(area for area in dialog.findChildren(QScrollArea) if area.objectName() != "speakerNotes")


def type_text(box, text):
    assert box.isEditable()
    box.lineEdit().setFocus()
    box.lineEdit().setText(text)


def press_enter(box):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(box.lineEdit(), Qt.Key.Key_Return)


def character_text(vm, i):
    card = vm.state().cards[i]
    return card.character_options[card.character_selected]


def wait_until(condition, milliseconds=500):
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        if condition():
            return True
        QTest.qWait(10)
    return condition()


def steps_along_the_focus_chain(first, second):
    count, widget = 0, first
    while widget is not second and count < 2000:
        widget = widget.nextInFocusChain()
        count += 1
    return count


def test_every_card_shows_its_player_box_then_its_character_box_and_the_character_box_is_never_hidden(
        tmp_path, make):
    from PySide6.QtCore import QPoint
    rig = NamingRig(tmp_path)
    vm, dialog, answerer = make(rig)
    player_boxes, character_boxes = players(dialog), characters(dialog)

    assert len(player_boxes) == len(character_boxes) == 4
    for text in (message("naming_player_label"), message("naming_character_label")):
        labels = label_texts(dialog, text)
        assert len(labels) == 4 and all(label.isVisible() for label in labels)
    for player, character in zip(player_boxes, character_boxes):
        at_player, at_character = player.mapTo(dialog, QPoint(0, 0)), character.mapTo(dialog, QPoint(0, 0))
        assert at_player.y() < at_character.y() or (at_player.x() < at_character.x()
                                                   and abs(at_player.y() - at_character.y()) < player.height())
        assert steps_along_the_focus_chain(player, character) < steps_along_the_focus_chain(character, player)
    music = character_boxes[2]
    assert music.isVisible() and not music.isEnabled()
    assert music.currentText() == "" and music.lineEdit().text() == ""
    assert not music.grab().isNull()
    assert character_boxes[1].isEnabled()

    type_text(player_boxes[1], "Eve")
    press_enter(player_boxes[1])

    assert vm.state().cards[1].options[vm.state().cards[1].selected] == "Eve"
    assert character_boxes[1].isVisible() and character_boxes[1].isEnabled()
    assert [character_boxes[1].itemText(k) for k in range(character_boxes[1].count())] \
        == vm.state().cards[1].character_options
    assert answerer.asked == []


@pytest.mark.parametrize("act", ["enter", "focus-leaves", "dialog-rejected", "enter-in-player-box"])
def test_a_typed_character_is_taken_on_enter_or_when_the_box_is_left_but_never_when_the_dialog_is_cancelled(
        tmp_path, make, act):
    rig = NamingRig(tmp_path)
    vm, dialog, answerer = make(rig)
    box = characters(dialog)[1]

    if act == "enter":
        type_text(box, "Pip")
        press_enter(box)
        assert character_text(vm, 1) == "Pip"
    elif act == "focus-leaves":
        type_text(box, "Bo")
        players(dialog)[3].setFocus()
        assert character_text(vm, 1) == "Bo"
    elif act == "dialog-rejected":
        type_text(box, "Cy")
        dialog.reject()
        assert dialog.isVisible() is False
        assert "Cy" not in vm.state().cards[1].character_options
    else:
        type_text(players(dialog)[1], "Eve")
        press_enter(players(dialog)[1])
        assert vm.state().cards[1].options[vm.state().cards[1].selected] == "Eve"

    assert vm.state().modal is None
    assert answerer.asked == []
    assert rig.player.played == []
    assert rig.saved == []


def test_the_character_suggestion_pop_up_lists_exactly_the_characters_the_card_offers(tmp_path, make):
    vm, dialog, _ = make(cc_rig(tmp_path))
    model = characters(dialog)[1].lineEdit().completer().model()

    listed = [model.index(row, 0).data() for row in range(model.rowCount())]

    assert listed == vm.state().cards[1].character_names == ["bram", "Grimble", "Yorick", "Zook"]


@pytest.mark.parametrize("target, focused, changes", [
    pytest.param("player", False, False, id="a-unfocused-player-box-lets-the-wheel-scroll-the-list"),
    pytest.param("character", False, False, id="b-unfocused-character-box-lets-the-wheel-scroll-the-list"),
    pytest.param("player", True, True, id="c-a-box-with-keyboard-focus-takes-the-wheel"),
])
def test_the_mouse_wheel_scrolls_the_list_over_a_box_unless_that_box_has_keyboard_focus(
        tmp_path, make, qt_app, target, focused, changes):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    vm, dialog, _ = make(NamingRig(tmp_path))
    box = (players if target == "player" else characters)(dialog)[0]
    scroll = scroll_area(dialog).verticalScrollBar()
    assert scroll.maximum() > 0
    if focused:
        box.setFocus(Qt.FocusReason.TabFocusReason)
        qt_app.processEvents()
        assert box.hasFocus()
    else:
        button(dialog, "Save").setFocus()
        qt_app.processEvents()
        assert not box.hasFocus()
    before, position = vm.state(), scroll.value()
    over_the_box = QPointF(box.mapTo(dialog, box.rect().center()))

    QTest.wheelEvent(dialog.windowHandle(), over_the_box, QPoint(0, -120))
    qt_app.processEvents()

    if changes:
        assert vm.state().cards[0].selected != before.cards[0].selected
    else:
        assert vm.state() == before
        assert scroll.value() > position


def test_play_shows_stop_while_the_clip_plays_and_a_clip_that_ends_changes_nothing_else_on_screen(tmp_path, make):
    rig = NamingRig(tmp_path)
    vm, dialog, answerer = make(rig)
    first = play_buttons(dialog)[0]

    first.click()
    assert first.text() == message("naming_stop")
    first.click()
    assert first.text() == message("naming_play")

    first.click()
    edit = players(dialog)[1].lineEdit()
    edit.setFocus()
    edit.setText("Ev")
    rig.player.finish()

    assert wait_until(lambda: first.text() == message("naming_play"))
    assert edit.text() == "Ev"
    assert vm.state().cards[1].selected == 0
    assert answerer.asked == []


def test_a_clip_that_ends_while_the_discard_question_is_open_does_not_open_a_second_question(tmp_path, make):
    rig = NamingRig(tmp_path)
    vm, dialog, answerer = make(rig)
    first = play_buttons(dialog)[0]
    first.click()
    vm.choose(1, option(vm, 1, "Zed"))
    answerer.hold = 800
    answerer.on_first = rig.player.finish

    dialog.reject()

    assert len(answerer.asked) == 1
    assert dialog.isVisible()
    assert wait_until(lambda: first.text() == message("naming_play"))


def cancel_without_changes(vm, dialog, answerer):
    button(dialog, "Cancel").click()


def save_then_yes(vm, dialog, answerer):
    answerer.answer = "yes"
    button(dialog, "Save").click()


def cancel_then_discard(vm, dialog, answerer):
    answerer.answer = "yes"
    vm.choose(1, option(vm, 1, "Zed"))
    button(dialog, "Cancel").click()


@pytest.mark.parametrize("leave", [
    pytest.param(cancel_without_changes, id="a-cancel-with-no-changes"),
    pytest.param(save_then_yes, id="b-save-then-yes"),
    pytest.param(cancel_then_discard, id="c-cancel-then-discard-yes"),
])
def test_closing_the_dialog_while_a_clip_plays_closes_the_player_however_the_dialog_is_left(tmp_path, make, leave):
    rig = NamingRig(tmp_path)
    vm, dialog, answerer = make(rig)
    play_buttons(dialog)[0].click()
    assert rig.player.playing() is True

    leave(vm, dialog, answerer)

    assert wait_until(lambda: not dialog.isVisible())
    assert rig.player.closes >= 1
    assert rig.player.playing() is False


LONG_PLAYER = "Bartholomew Montgomery Fitzgerald Worthington the Third of Westmarch"
LONG_CHARACTER = "Archibald Ignatius Bellweather Thistlewood of the Seven Silver Rivers and the Eastern Marches"
MARKUP_PLAYER = "<b>Dave</b><img src=x>"
MARKUP_CHARACTER = "<i>Grimble</i><h1>Big</h1>"


def matched_rig(root, player, character):
    from naming_fakes import NamingRig, default_speakers
    speakers = default_speakers()
    speakers["SPEAKER_01"].update(name=player, character=character, character_id="")
    return NamingRig(root, speakers=speakers)


def match_label(vm, dialog):
    text = vm.state().cards[0].match
    labels = label_texts(dialog, text)
    assert len(labels) == 1
    return labels[0]


def test_the_recognised_as_hint_shows_player_and_character_names_as_typed_never_parsed_as_markup(tmp_path, make):
    from PySide6.QtCore import Qt
    vm, dialog, _ = make(matched_rig(tmp_path, MARKUP_PLAYER, MARKUP_CHARACTER))
    assert MARKUP_PLAYER in vm.state().cards[0].match and MARKUP_CHARACTER in vm.state().cards[0].match

    label = match_label(vm, dialog)

    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.text() == vm.state().cards[0].match


def test_a_very_long_player_and_character_name_in_the_recognised_as_hint_wraps_inside_the_card(tmp_path, make):
    vm, dialog, _ = make(matched_rig(tmp_path, LONG_PLAYER, LONG_CHARACTER))
    assert LONG_PLAYER in vm.state().cards[0].match and LONG_CHARACTER in vm.state().cards[0].match
    area = scroll_area(dialog)
    viewport = area.viewport()

    label = match_label(vm, dialog)

    assert viewport.width() <= 600
    assert area.horizontalScrollBar().maximum() == 0
    assert not area.horizontalScrollBar().isVisible()
    assert area.widget().width() <= viewport.width()
    assert label.mapTo(viewport, label.rect().bottomRight()).x() <= viewport.width()
    assert label.height() > label.fontMetrics().lineSpacing()


@pytest.mark.parametrize("which", ["player", "character"])
def test_a_long_saved_name_loaded_into_a_box_opens_showing_its_start_not_its_end(tmp_path, make, which):
    _, dialog, _ = make(matched_rig(tmp_path, LONG_PLAYER, LONG_CHARACTER))
    box = (players if which == "player" else characters)(dialog)[0]
    expected = LONG_PLAYER if which == "player" else LONG_CHARACTER

    assert box.lineEdit().text() == expected
    assert box.lineEdit().cursorPosition() == 0
