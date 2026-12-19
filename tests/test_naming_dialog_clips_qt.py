import re
import string
import time

import pytest
from naming_fakes import NamingRig, message
from qt_fakes import qt_application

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


@pytest.fixture
def opened(qt_app, tmp_path):
    from PySide6.QtTest import QTest

    from app.naming_dialog import NamingDialog
    made = []

    def build():
        rig = NamingRig(tmp_path)
        for name in ("SPEAKER_01.2.flac", "SPEAKER_01.3.flac"):
            (rig.session / "speakers" / name).write_bytes(b"clip")
        vm = rig.vm()
        dialog = NamingDialog(vm)
        made.append(dialog)
        dialog.resize(600, 560)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return rig, vm, dialog

    yield build
    for dialog in made:
        dialog.done(0)


def pos(number, count):
    return message("naming_clip_position", number=number, count=count)


def position_pattern():
    from app.messages import MESSAGES
    parts = []
    for literal, field, _, _ in string.Formatter().parse(MESSAGES["naming_clip_position"]):
        parts.append(re.escape(literal))
        if field is not None:
            parts.append(r"\d+")
    return re.compile("".join(parts))


def play_buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return [b for b in dialog.findChildren(QPushButton)
            if b.text() in (message("naming_play"), message("naming_stop"))]


def player_boxes(dialog):
    from PySide6.QtWidgets import QComboBox
    return [c for c in dialog.findChildren(QComboBox) if c.accessibleName() == message("naming_player_label")]


def rect_in(dialog, widget):
    from PySide6.QtCore import QPoint, QRect
    return QRect(widget.mapTo(dialog, QPoint(0, 0)), widget.size())


def captions_beside(dialog, play):
    """Visible labels on Play's row, left of it, that are empty or read like a clip position."""
    from PySide6.QtWidgets import QLabel
    play_rect = rect_in(dialog, play)
    pattern = position_pattern()
    found = []
    for label in dialog.findChildren(QLabel):
        if not label.isVisible():
            continue
        rect = rect_in(dialog, label)
        on_row = play_rect.top() <= rect.center().y() <= play_rect.bottom()
        if on_row and rect.right() <= play_rect.left() and (not label.text() or pattern.fullmatch(label.text())):
            found.append(label)
    return found


def wait_until(condition, milliseconds=500):
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        if condition():
            return True
        QTest.qWait(10)
    return condition()


def test_a_card_with_several_clips_shows_its_position_beside_play_and_one_clip_cards_show_nothing(opened):
    rig, vm, dialog = opened()
    buttons = play_buttons(dialog)

    captions = [captions_beside(dialog, button) for button in buttons]

    assert [[c.text() for c in found] for found in captions] == [[pos(1, 3)], [], [], []]
    assert buttons[0].accessibleDescription() == pos(1, 3)
    assert [b.accessibleDescription() for b in buttons[1:]] == [""] * 3


def test_a_clip_that_ends_updates_the_position_and_play_without_moving_either_or_touching_typed_text(opened):
    rig, vm, dialog = opened()
    first = play_buttons(dialog)[0]
    caption = captions_beside(dialog, first)[0]
    before = (rect_in(dialog, first), rect_in(dialog, caption))

    first.click()
    box = player_boxes(dialog)[1]
    box.lineEdit().setFocus()
    box.lineEdit().setText("Ev")
    rig.player.finish()

    assert wait_until(lambda: caption.text() == pos(2, 3))
    assert first.accessibleDescription() == pos(2, 3)
    assert first.text() == message("naming_play")
    assert box.lineEdit().text() == "Ev"
    assert (rect_in(dialog, first), rect_in(dialog, caption)) == before


def test_stopping_a_clip_moves_the_position_on_at_once(opened):
    rig, vm, dialog = opened()
    first = play_buttons(dialog)[0]
    caption = captions_beside(dialog, first)[0]

    first.click()
    first.click()

    assert caption.text() == pos(2, 3)
    assert first.accessibleDescription() == pos(2, 3)
    assert first.text() == message("naming_play")
