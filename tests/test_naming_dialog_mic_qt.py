import time

import pytest
from mic_fakes import NO_PARTY, MicRig, mic_name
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
def show(qt_app):
    from PySide6.QtTest import QTest

    from app.naming_dialog import NamingDialog
    made = []

    def build(rig):
        vm = rig.vm()
        dialog = NamingDialog(vm)
        made.append(dialog)
        dialog.resize(600, 560)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return vm, dialog

    yield build
    for dialog in made:
        dialog.done(0)


def boxes(widget, key="naming_player_label"):
    from PySide6.QtWidgets import QComboBox
    return [c for c in widget.findChildren(QComboBox) if c.accessibleName() == message(key)]


def play_buttons(widget):
    from PySide6.QtWidgets import QPushButton
    return [b for b in widget.findChildren(QPushButton)
            if b.text() in (message("naming_play"), message("naming_stop"))]


def labels(widget, text):
    from PySide6.QtWidgets import QLabel
    return [label for label in widget.findChildren(QLabel) if label.text() == text and label.isVisible()]


def top_left(dialog, widget):
    from PySide6.QtCore import QPoint
    return widget.mapTo(dialog, QPoint(0, 0))


def mic_card(dialog):
    widget = labels(dialog, message("naming_mic_title"))[0].parentWidget()
    while not boxes(widget):
        widget = widget.parentWidget()
    return widget


def holds_focus(app, box):
    return app.focusWidget() in (box, box.lineEdit())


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


def test_the_mic_card_comes_first_with_a_name_box_and_play_and_takes_the_focus(tmp_path, show, qt_app):
    vm, dialog = show(MicRig(tmp_path))

    card = mic_card(dialog)

    assert len(boxes(card)) == 1 and len(play_buttons(card)) == 1
    box = boxes(card)[0]
    assert boxes(card, "naming_character_label") == []
    assert len(boxes(dialog)) == 5 and len(boxes(dialog, "naming_character_label")) == 4
    table_boxes = [b for b in boxes(dialog) if b is not box]
    assert all(top_left(dialog, box).y() < top_left(dialog, other).y() for other in table_boxes)
    first_table_title = labels(dialog, "Speaker 1")[0]
    assert top_left(dialog, box).y() < top_left(dialog, first_table_title).y()
    assert holds_focus(qt_app, box)
    assert box.currentText() == "Quinn"
    for key in ("naming_mic_from_settings", "naming_mic_note"):
        assert len(labels(card, message(key))) == 1, key


def test_the_mic_box_lines_up_with_the_table_boxes_and_is_described_by_the_note(tmp_path, show):
    vm, dialog = show(MicRig(tmp_path))

    box = boxes(mic_card(dialog))[0]

    assert {top_left(dialog, b).x() for b in boxes(dialog)} == {top_left(dialog, box).x()}
    assert box.accessibleDescription() == message("naming_mic_note")


def test_the_tab_order_runs_mic_play_mic_box_then_the_first_table_card(tmp_path, show):
    vm, dialog = show(MicRig(tmp_path))
    card = mic_card(dialog)
    box, play = boxes(card)[0], play_buttons(card)[0]
    first_table_play = sorted((b for b in play_buttons(dialog) if b is not play),
                              key=lambda b: top_left(dialog, b).y())[0]

    for first, second in ((play, box), (box, first_table_play)):
        assert steps_along_the_focus_chain(first, second) < steps_along_the_focus_chain(second, first)


def test_a_name_typed_in_the_mic_box_and_entered_is_taken_and_shown(tmp_path, show):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    vm, dialog = show(MicRig(tmp_path))
    card = mic_card(dialog)
    box = boxes(card)[0]

    box.lineEdit().setFocus()
    box.lineEdit().setText("Nia")
    QTest.keyClick(box.lineEdit(), Qt.Key.Key_Return)

    assert mic_name(vm) == "Nia"
    assert box.currentText() == "Nia"
    assert len(labels(card, message("naming_mic_set"))) == 1


def test_a_mic_clip_that_ends_returns_its_button_to_play_and_keeps_text_being_typed_elsewhere(tmp_path, show):
    rig = MicRig(tmp_path)
    vm, dialog = show(rig)
    card = mic_card(dialog)
    button = play_buttons(card)[0]
    button.click()
    assert button.text() == message("naming_stop")
    other = sorted((b for b in boxes(dialog) if b is not boxes(card)[0]),
                   key=lambda b: top_left(dialog, b).y())[1]
    other.lineEdit().setFocus()
    other.lineEdit().setText("Ev")

    rig.player.finish()

    assert wait_until(lambda: button.text() == message("naming_play"))
    assert other.lineEdit().text() == "Ev"


def test_a_screen_without_a_mic_track_has_only_the_table_boxes_and_focuses_the_first(tmp_path, show, qt_app):
    vm, dialog = show(NamingRig(tmp_path))

    found = sorted(boxes(dialog), key=lambda b: top_left(dialog, b).y())

    assert len(found) == 4
    assert holds_focus(qt_app, found[0])


def test_an_unnamed_mic_box_is_empty_with_its_placeholder_and_stays_so_when_left(tmp_path, show, qt_app):
    vm, dialog = show(MicRig(tmp_path, party=NO_PARTY, my_name='""'))
    box = boxes(mic_card(dialog))[0]

    assert box.currentText() == "" and box.lineEdit().text() == ""
    assert box.lineEdit().placeholderText() == message("naming_name_placeholder")

    box.lineEdit().setFocus()
    boxes(dialog)[-1].lineEdit().setFocus()
    qt_app.processEvents()

    assert box.currentText() == "" and box.lineEdit().text() == ""
    assert vm.state().mic.selected == -1
    assert vm.state().notice == ""
