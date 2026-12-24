"""The Backgrounds and Edit facts dialogs on screen: getting there and back, closing and the keyboard."""
import sys
import time
from types import SimpleNamespace

import pytest
from memory_edit_fakes import (A, B, C, NOW, JobSwitch, app_dir, entry, fact_texts, files_under, fixture_h,
                               randy, write_party)
from memory_fakes import S
from memory_select_fakes import fct, write_store
from qt_fakes import qt_application

pytest.importorskip("PySide6")

CLOSE_QUESTION = "You've typed something that isn't saved. Close without saving?"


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
    made = []

    def shown(widget):
        made.append(widget)
        widget.show()
        widget.activateWindow()
        QTest.qWaitForWindowActive(widget)
        qt_app.processEvents()
        return widget

    yield shown
    for widget in made:
        widget.hide()
        widget.deleteLater()


def visible(parent, kind):
    return [w for w in parent.findChildren(kind) if w.isVisible()]


def button(parent, text):
    from PySide6.QtWidgets import QPushButton
    (found,) = [b for b in visible(parent, QPushButton) if b.text() == text]
    return found


def the_list(dialog):
    from PySide6.QtWidgets import QListWidget
    (found,) = visible(dialog, QListWidget)
    return found


def the_box(dialog):
    from PySide6.QtWidgets import QPlainTextEdit
    (found,) = [w for w in visible(dialog, QPlainTextEdit) if not w.isReadOnly()]
    return found


def texts(widget):
    return [widget.item(i).text() for i in range(widget.count())]


def click_row(widget, start):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    (row,) = [i for i, text in enumerate(texts(widget)) if text.startswith(start)]
    item = widget.item(row)
    widget.scrollToItem(item)
    QTest.mouseClick(widget.viewport(), Qt.MouseButton.LeftButton, pos=widget.visualItemRect(item).center())


def type_into(box, text):
    from PySide6.QtTest import QTest
    box.setFocus()
    QTest.keyClicks(box, text)


def key(name):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QTest.keyClick(QApplication.focusWidget(), getattr(Qt.Key, f"Key_{name}"))
    QApplication.processEvents()
    return QApplication.focusWidget()


def tabbed_through(presses=12):
    from PySide6.QtWidgets import QApplication
    seen = [QApplication.focusWidget()]
    for _ in range(presses):
        seen.append(key("Tab"))
    return seen


def in_modal(act, handle, kind):
    """Runs `act`; if a modal `kind` comes up meanwhile, `handle(it)` answers it. Returns how many did."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    seen, failures, tries, done = [], [], [], []
    before = QApplication.activeWindow()

    def poke():
        widget = QApplication.activeModalWidget()
        if not isinstance(widget, kind) or not widget.isVisible():
            tries.append(1)
            if len(tries) < 100 and not (done and len(tries) > 10):
                QTimer.singleShot(10, poke)
            return
        seen.append(widget)
        try:
            handle(widget)
        except BaseException as failed:
            failures.append(failed)
        finally:
            if widget.isVisible():
                widget.done(0)

    QTimer.singleShot(0, poke)
    act()
    done.append(True)
    deadline = time.monotonic() + 0.4
    while time.monotonic() < deadline and not seen:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    if failures:
        raise failures[0]
    if before is not None and before.isVisible():
        # The offscreen platform does not hand the window back after a modal closes, as a desktop does.
        before.activateWindow()
        QApplication.processEvents()
    return len(seen)


def message_box(act, handle):
    from PySide6.QtWidgets import QMessageBox
    return in_modal(act, handle, QMessageBox)


def answer_close(yes):
    def handle(box):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        assert box.text() == CLOSE_QUESTION
        assert box.icon() == QMessageBox.Icon.NoIcon
        assert box.textFormat() == Qt.TextFormat.PlainText
        no = box.button(QMessageBox.StandardButton.No)
        assert box.defaultButton() is no and box.escapeButton() is no
        box.button(QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No).click()
    return handle


def run_the_app(monkeypatch, tmp_path, body):
    """Start the real entry point over a temporary campaign and run `body(window)` where its event loop would."""
    import app.__main__ as entry_point
    data, settings = tmp_path / "data", tmp_path / "settings"
    campaign = data / "Camp"
    campaign.mkdir(parents=True)
    write_party(campaign, {"Anthony": "Ra"})
    built, failures = [], []

    class KeptWindow(entry_point.RecordingWindow):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            built.append(self)

    def loop():
        window = built[0]
        try:
            body(window)
        except BaseException as failed:
            failures.append(failed)
        finally:
            window.timer.stop()
            window.process_panel.timer.stop()
            window.close()
            window.deleteLater()
        return 0

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    for name, stand_in in {
            "hold_app_mutex": lambda: None, "QApplication": lambda argv: SimpleNamespace(exec=loop),
            "apply_theme": lambda app: None, "apply_app_icon": lambda app: None, "FlacEncoder": lambda: None,
            "KeyringStore": lambda: None, "needs_wizard": lambda *a: False,
            "startup_paths": lambda *a: (data, settings),
            "_update_wiring": lambda s: SimpleNamespace(available=lambda: False, start=lambda: None,
                                                        tick=lambda idle: None, state=lambda: None),
            "RecordingWindow": KeptWindow}.items():
        monkeypatch.setattr(entry_point, name, stand_in)
    assert entry_point.main() == 0
    if failures:
        raise failures[0]
    return campaign


def close_without_being_asked(dialog):
    """Closes a dialog whose text is saved; an unexpected question fails the test instead of blocking it."""
    assert message_box(button(dialog, "Close").click, lambda box: None) == 0
    assert not dialog.isVisible()


def through_the_dialog(window, text, act):
    """Press the Campaign tab's button `text` and run `act(dialog)` inside the dialog's own event loop."""
    from PySide6.QtWidgets import QDialog
    press = button(window.encyclopedia, text)
    assert in_modal(press.click, act, QDialog) == 1


def test_a_background_and_a_fact_written_from_an_empty_campaign_show_on_the_tab_at_once(
        tmp_path, qt_app, monkeypatch):
    def write_background(dialog):
        assert dialog.windowTitle() == "Character backgrounds: Camp"
        click_row(the_list(dialog), "Ra (Anthony)")
        type_into(the_box(dialog), "Grew up in the mines.")
        button(dialog, "Save").click()
        close_without_being_asked(dialog)

    def write_fact(dialog):
        assert dialog.windowTitle() == "Facts about Ra"
        button(dialog, "Add a fact").click()
        type_into(the_box(dialog), "Ra hates rope.")
        button(dialog, "Save").click()
        close_without_being_asked(dialog)

    def body(window):
        panel = window.encyclopedia
        window.vm.select_campaign("Camp")
        window.tabs.setCurrentWidget(panel)
        qt_app.processEvents()

        through_the_dialog(window, "Backgrounds…", write_background)
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        click_row(panel.entries, "Ra")
        qt_app.processEvents()
        assert "Grew up in the mines." in texts(panel.lines)

        through_the_dialog(window, "Edit facts…", write_fact)
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        assert panel.page_title.text() == "Ra"
        assert any(line.startswith("Ra hates rope.") for line in texts(panel.lines))

    campaign = run_the_app(monkeypatch, tmp_path, body)

    ra = entry(campaign, "person-ra")
    assert (ra.background, [f.text for f in ra.facts]) == ("Grew up in the mines.", ["Ra hates rope."])


def test_after_a_refused_change_of_who_knows_it_the_box_takes_the_newer_wording_and_saves_it(
        tmp_path, qt_app, show):
    from app.facts_dialog import FactsDialog
    from app.facts_vm import FactsViewModel
    camp = fixture_h(tmp_path)
    dialog = show(FactsDialog(FactsViewModel(camp.dir, "person-randy", busy=JobSwitch(), now=lambda: NOW), None))
    click_row(the_list(dialog), A)
    button(dialog, "Change").click()
    visible_radios(dialog)[1].click()
    write_store(camp.dir, [randy(facts=(fct(f"{S}-f1", "The job's version.", S),) + randy().facts[1:])])

    button(dialog, "Save").click()

    assert the_box(dialog).toPlainText() == "The job's version."
    button(dialog, "Save").click()
    assert fact_texts(camp.dir) == ["The job's version.", B, C]
    assert entry(camp.dir).removed_facts == ()
    close_without_being_asked(dialog)


MARKUP = "<b>x</b>"


def assert_markup_is_plain(dialog):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    marked = [label for label in visible(dialog, QLabel) if "<b>" in label.text()]
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in marked)
    return marked


def open_backgrounds(tmp_path, show):
    from app.backgrounds_dialog import BackgroundsDialog
    from app.backgrounds_vm import BackgroundsViewModel
    camp = fixture_h(tmp_path, party={"Nolan": MARKUP})
    vm = BackgroundsViewModel(camp.dir, app_dir=app_dir(tmp_path), busy=JobSwitch(), now=lambda: NOW)
    return camp, show(BackgroundsDialog(vm, None))


def backgrounds_by_keyboard(tmp_path, show, qt_app):
    camp, dialog = open_backgrounds(tmp_path, show)
    names, box = the_list(dialog), the_box(dialog)
    before = files_under(camp.dir / "memory")
    assert f"{MARKUP} (Nolan)" in texts(names)
    assert assert_markup_is_plain(dialog)
    assert qt_app.focusWidget() is names
    assert key("Tab") is box
    type_into(box, "Unsaved.")
    assert key("Tab") is not box
    assert box.toPlainText() == "Unsaved."
    seen = tabbed_through()
    assert {names, box, button(dialog, "Save"), button(dialog, "Close")} <= set(seen)

    assert message_box(lambda: key("Escape"), answer_close(False)) == 1
    assert dialog.isVisible() and box.toPlainText() == "Unsaved."
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible() and box.toPlainText() == "Unsaved."
    click_row(names, "Randy")
    assert box.toPlainText() == ""
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible()
    assert message_box(dialog.close, answer_close(True)) == 1
    assert not dialog.isVisible()
    assert files_under(camp.dir / "memory") == before


def facts_by_keyboard(tmp_path, show, qt_app):
    from app.facts_dialog import FactsDialog
    from app.facts_vm import FactsViewModel
    camp = fixture_h(tmp_path, randy_entry=randy(facts=(fct(f"{S}-f1", MARKUP, S), fct(f"{S}-f2", "Second.", S))))
    dialog = show(FactsDialog(FactsViewModel(camp.dir, "person-randy", busy=JobSwitch(), now=lambda: NOW), None))
    facts = the_list(dialog)
    before = files_under(camp.dir / "memory")
    assert texts(facts)[0].startswith(MARKUP + " (")
    add, change, delete, close = (button(dialog, t) for t in ("Add a fact", "Change", "Delete", "Close"))
    assert qt_app.focusWidget() is facts
    assert {facts, add, change, delete, close} <= set(tabbed_through())

    facts.setFocus()
    assert message_box(lambda: key("Return"), lambda box: None) == 0
    delete.setFocus()
    assert message_box(lambda: key("Return"), lambda box: None) == 0

    def keep_by_return(box):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        assert box.icon() == QMessageBox.Icon.NoIcon and box.textFormat() == Qt.TextFormat.PlainText
        assert MARKUP in box.text()
        assert box.defaultButton().text() == "Keep it" and box.escapeButton().text() == "Keep it"
        key("Return")

    assert message_box(delete.click, keep_by_return) == 1
    assert files_under(camp.dir / "memory") == before and facts.count() == 2

    change.setFocus()
    key("Space")
    box = the_box(dialog)
    assert qt_app.focusWidget() is box and box.toPlainText() == MARKUP
    key("Return")
    typed = box.toPlainText()
    assert "\n" in typed
    seen = tabbed_through()
    (chosen,) = [r for r in visible_radios(dialog) if r.isChecked()]
    assert {box, chosen, button(dialog, "Save"), button(dialog, "Cancel"), close} <= set(seen)

    assert message_box(lambda: key("Escape"), answer_close(False)) == 1
    assert dialog.isVisible() and box.toPlainText() == typed
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible() and box.toPlainText() == typed
    assert message_box(close.click, answer_close(True)) == 1
    assert not dialog.isVisible()
    assert files_under(camp.dir / "memory") == before


def visible_radios(dialog):
    from PySide6.QtWidgets import QRadioButton
    return visible(dialog, QRadioButton)


@pytest.mark.parametrize("walk", [backgrounds_by_keyboard, facts_by_keyboard])
def test_unsaved_text_is_asked_about_return_never_deletes_and_the_keyboard_reaches_everything(
        tmp_path, qt_app, show, walk):
    walk(tmp_path, show, qt_app)
