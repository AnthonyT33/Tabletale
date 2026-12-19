import pytest
from naming_fakes import NamingRig
from qt_fakes import qt_application
from resplit_fakes import write_run

pytest.importorskip("PySide6")

HOSTILE = "<b>x</b> clusters"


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

    def build(notes):
        rig = NamingRig(tmp_path)
        write_run(rig.work, ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_03"],
                  requested={"min": 4, "max": 5, "source": "campaign"}, notes=notes)
        vm = rig.vm()
        dialog = NamingDialog(vm)
        made.append(dialog)
        dialog.resize(600, 520)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return vm, dialog

    yield build
    for dialog in made:
        dialog.done(0)


def notes_box(dialog):
    from PySide6.QtWidgets import QScrollArea
    return dialog.findChild(QScrollArea, "speakerNotes")


def label_with(dialog, text):
    from PySide6.QtWidgets import QLabel
    found = [label for label in dialog.findChildren(QLabel) if label.text() == text]
    assert len(found) == 1
    return found[0]


def test_the_voices_line_and_the_notes_show_stored_text_literally_and_wrap(opened):
    from PySide6.QtCore import Qt
    vm, dialog = opened([HOSTILE])
    state = vm.state()

    voices = label_with(dialog, state.voices)
    box = notes_box(dialog)
    notes = box.widget()

    assert HOSTILE in state.engine_notes
    assert notes.text() == state.engine_notes
    for label in (voices, notes):
        assert label.textFormat() == Qt.TextFormat.PlainText
        assert label.wordWrap() is True
    assert voices.isVisible() and box.isVisible() and notes.isVisible()
    assert voices.property("alert") is True


def test_with_no_notes_the_notes_box_and_its_label_are_hidden(opened):
    vm, dialog = opened(None)

    box = notes_box(dialog)

    assert box is not None
    assert not box.isVisible() and not box.widget().isVisible()
    assert label_with(dialog, vm.state().voices).isVisible()


def first_player_box(dialog):
    return dialog.cards[0].choice


def holds_focus(widget):
    from PySide6.QtWidgets import QApplication
    focus = QApplication.focusWidget()
    return focus is not None and (focus is widget or widget.isAncestorOf(focus))


def tab_cycle(dialog, start, key):
    """Every widget focus lands on, in order, pressing `key` from `start` until it comes back round."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    start.setFocus()
    QApplication.processEvents()
    visited = []
    for _ in range(40):
        QTest.keyClick(QApplication.focusWidget(), key)
        visited.append(QApplication.focusWidget())
        if visited[-1] is start:
            return visited
    raise AssertionError("focus never came back round")


@pytest.mark.parametrize("notes", [[HOSTILE], None], ids=["with-notes", "without-notes"])
def test_the_dialog_opens_with_focus_in_the_first_player_box(opened, notes):
    _, dialog = opened(notes)

    assert holds_focus(first_player_box(dialog))


def test_the_notes_box_is_a_tab_stop_and_does_not_take_focus_on_open(opened):
    from PySide6.QtCore import Qt
    _, dialog = opened([HOSTILE])
    box = notes_box(dialog)

    assert box.isVisible() is True
    assert box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert not holds_focus(box)


def test_tab_from_cancel_wraps_to_the_notes_box_which_comes_before_the_first_player_box(opened):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton
    _, dialog = opened([HOSTILE])
    box = notes_box(dialog)
    cancel = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Cancel")

    after_cancel = tab_cycle(dialog, cancel, Qt.Key.Key_Tab)

    assert after_cancel[0] is box
    first_card = [w for w in after_cancel if first_player_box(dialog).isAncestorOf(w)
                  or w is first_player_box(dialog)]
    assert first_card
    assert after_cancel.index(first_card[0]) > 0
    assert after_cancel.index(first_card[0]) < after_cancel.index(cancel)
