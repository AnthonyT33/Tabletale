import os
import subprocess
import sys
from pathlib import Path

import pytest
from naming_fakes import message
from qt_fakes import qt_application
from split_fakes import C1_TALK, C7_TALK, Splits, split_rig

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parent.parent
HOSTILE = "<b>x</b>"
NOTE = "Found only 2 clusters. The speaker count may be wrong."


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

    def build(talk=C1_TALK, *, seam=True, **kwargs):
        rig = split_rig(tmp_path / f"r{len(made)}", talk, **kwargs)
        splits = Splits()
        vm = rig.vm(on_split=splits if seam else None)
        dialog = NamingDialog(vm)
        made.append(dialog)
        dialog.resize(600, 560)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return rig, vm, dialog, splits

    yield build
    for dialog in made:
        dialog.done(0)


def split_buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return [b for b in dialog.findChildren(QPushButton) if b.text() == message("naming_split_button")]


def button_named(dialog, text):
    from PySide6.QtWidgets import QPushButton
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == text)


def labels_with(dialog, text):
    from PySide6.QtWidgets import QLabel
    return [label for label in dialog.findChildren(QLabel) if label.text() == text]


def holds_focus(widget):
    from PySide6.QtWidgets import QApplication
    focus = QApplication.focusWidget()
    return focus is not None and (focus is widget or widget.isAncestorOf(focus))


def tab_cycle(start):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    start.setFocus()
    QApplication.processEvents()
    visited = []
    for _ in range(60):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        visited.append(QApplication.focusWidget())
        if visited[-1] is start:
            return visited
    raise AssertionError("focus never came back round")


def test_an_offered_split_shows_its_line_literally_and_a_split_further_button(opened):
    from PySide6.QtCore import Qt
    _, vm, dialog, _ = opened(placeholders=[HOSTILE, "Speaker 2", "Speaker 3", "Speaker 4"])
    state = vm.state()

    lines = labels_with(dialog, state.split)
    buttons = split_buttons(dialog)

    assert state.split == message("naming_split_line", speaker=HOSTILE, percent=82)
    assert len(lines) == 1 and len(buttons) == 1
    assert lines[0].textFormat() == Qt.TextFormat.PlainText
    assert lines[0].wordWrap() is True
    assert lines[0].isVisible() and buttons[0].isVisible()
    assert buttons[0].accessibleDescription() == state.split


def test_without_an_offer_neither_the_line_nor_the_button_is_shown(opened):
    from PySide6.QtWidgets import QLabel
    _, vm, dialog, _ = opened(seam=False)

    assert vm.state().split == ""
    assert not any(b.isVisible() for b in split_buttons(dialog))
    assert not any("Split further" in label.text() for label in dialog.findChildren(QLabel) if label.isVisible())


def test_the_button_is_a_tab_stop_straight_after_the_notes_box_and_before_the_first_card(opened):
    _, _, dialog, _ = opened(C7_TALK, notes=[NOTE])
    from PySide6.QtWidgets import QScrollArea
    notes = dialog.findChild(QScrollArea, "speakerNotes")
    split = split_buttons(dialog)[0]
    cancel = button_named(dialog, "Cancel")

    visited = tab_cycle(cancel)

    assert visited[0] is notes
    assert visited[1] is split


def test_with_no_notes_box_the_button_is_the_first_stop_after_cancel(opened):
    _, _, dialog, _ = opened()
    split = split_buttons(dialog)[0]

    visited = tab_cycle(button_named(dialog, "Cancel"))

    assert visited[0] is split


@pytest.fixture
def patched_exec(monkeypatch):
    """Replaces the Re-split dialog's exec; `answer` runs against the dialog and the model it was made on."""
    from app.resplit_dialog import ResplitDialog
    seen = []

    def install(vm, answer):
        real = vm.open_split
        made = []

        def open_split():
            made.append(real())
            return made[-1]

        vm.open_split = open_split

        def exec_(dialog):
            from PySide6.QtWidgets import QLineEdit
            seen.append((dialog, dialog.windowTitle(), dialog.findChild(QLineEdit).text(),
                         dialog.parent(), made[-1]))
            answer(made[-1])
            return 0

        monkeypatch.setattr(ResplitDialog, "exec", exec_)
        return seen

    return install


def confirm(model):
    model.request_start()
    model.answer_start(True)


def decline(model):
    return None


def test_pressing_the_button_opens_the_re_split_dialog_on_the_offered_model_with_the_count_filled_in(
        opened, patched_exec):
    rig, vm, dialog, _ = opened()
    seen = patched_exec(vm, decline)

    split_buttons(dialog)[0].click()

    assert len(seen) == 1
    resplit, title, count, parent, model = seen[0]
    assert title == message("resplit_title", session=rig.session.name)
    assert count == "5"
    assert parent is dialog
    assert model.state().help == message("resplit_help_split")
    assert labels_with(resplit, message("resplit_help_split")) != []


def test_a_confirmed_split_closes_the_naming_dialog_as_accepted_and_stops_the_player(opened, patched_exec):
    from PySide6.QtWidgets import QDialog
    rig, vm, dialog, splits = opened()
    patched_exec(vm, confirm)

    split_buttons(dialog)[0].click()

    assert splits.calls == [(rig.session, 5)]
    assert not dialog.isVisible()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert rig.player.stops >= 1 and rig.player.closes >= 1


def test_a_cancelled_split_leaves_the_naming_dialog_open_with_its_picks_and_the_focus_on_the_button(
        opened, patched_exec):
    rig, vm, dialog, splits = opened()
    vm.choose(0, vm.state().cards[0].options.index("Ann"))
    before = [card.selected for card in vm.state().cards]
    patched_exec(vm, decline)

    split_buttons(dialog)[0].click()

    assert splits.calls == []
    assert dialog.isVisible()
    assert [card.selected for card in vm.state().cards] == before
    assert vm.state().finished is False
    assert rig.player.closes == 0
    assert holds_focus(split_buttons(dialog)[0])


@pytest.mark.parametrize("module", ["app.naming_dialog", "app.voice_sample_dialog"])
def test_each_dialog_module_imports_cleanly_when_it_is_the_first_thing_imported(module):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}

    done = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)

    assert done.returncode == 0, done.stderr[-800:]
