"""The Add an entry dialog on screen: from an empty Campaign tab to the new page, closing and the keyboard."""
import pytest
from memory_edit_fakes import NOW, JobSwitch, app_dir, files_under, fixture_h, store_of
from memory_select_fakes import ent
from test_memory_edit_qt import (answer_close, assert_markup_is_plain, button, key, message_box,
                                 qt_app, run_the_app, show, tabbed_through, through_the_dialog,  # noqa: F401
                                 type_into, visible)

pytest.importorskip("PySide6")

ADD = "Add an entry…"


def box(dialog, name):
    from PySide6.QtWidgets import QLineEdit, QPlainTextEdit
    (found,) = [w for kind in (QLineEdit, QPlainTextEdit) for w in visible(dialog, kind)
                if w.accessibleName() == name]
    return found


def boxes(dialog):
    return (box(dialog, "Name"), box(dialog, "Other names (optional)"), box(dialog, "Summary (optional)"))


def radios(dialog):
    from PySide6.QtWidgets import QRadioButton
    found = {r.text(): r for r in visible(dialog, QRadioButton)}
    return [found[t] for t in ("Person (not a player character)", "Place", "Faction")]


def contents(dialog):
    name, names, summary = boxes(dialog)
    return name.text(), names.text(), summary.toPlainText()


def shown_texts(dialog):
    from PySide6.QtWidgets import QLabel
    return [label.text().replace("\u200b", "") for label in visible(dialog, QLabel)]


def test_a_place_added_on_an_empty_campaign_opens_its_page_ready_for_facts_and_summary(
        tmp_path, qt_app, monkeypatch):  # noqa: F811
    def add_a_place(dialog):
        assert dialog.windowTitle() == "Add an entry: Camp"
        radios(dialog)[1].click()
        type_into(box(dialog, "Name"), "Old Watch")
        button(dialog, "Add").click()
        assert not dialog.isVisible()

    def body(window):
        panel = window.encyclopedia
        window.vm.select_campaign("Camp")
        window.tabs.setCurrentWidget(panel)
        qt_app.processEvents()
        assert button(panel, ADD).x() < button(panel, "Backgrounds…").x()

        assert message_box(lambda: through_the_dialog(window, ADD, add_a_place), lambda box: None) == 0
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        assert panel.page_title.text() == "Old Watch"
        assert panel.entries.currentItem().text().startswith("Old Watch")
        button(panel, "Edit facts…")
        button(panel, "Edit summary…")
        assert window.focusWidget() is button(panel, ADD)

    campaign = run_the_app(monkeypatch, tmp_path, body)

    assert [(e.kind, e.name) for e in store_of(campaign).entities.values()] == [("place", "Old Watch")]


def test_typed_text_is_asked_about_return_never_adds_and_the_keyboard_reaches_everything(
        tmp_path, qt_app, show):  # noqa: F811
    from app.add_entry_dialog import AddEntryDialog
    from app.add_entry_vm import AddEntryViewModel
    camp = fixture_h(tmp_path, extra=[ent("place-b-x-b", "<b>x</b>")])
    dialog = show(AddEntryDialog(AddEntryViewModel(camp.dir, app_dir=app_dir(tmp_path), busy=JobSwitch(),
                                                   now=lambda: NOW), None))
    person, place, faction = radios(dialog)
    name, names, summary = boxes(dialog)
    add, close = button(dialog, "Add"), button(dialog, "Close")
    before = files_under(camp.dir / "memory")

    assert [r.isChecked() for r in (person, place, faction)] == [False, False, False]
    assert qt_app.focusWidget() is person
    assert key("Tab") is name
    name.clearFocus()
    close.setFocus()
    assert person in tabbed_through()
    person.setFocus()
    key("Space")
    assert person.isChecked()
    key("Right")
    assert place.isChecked()

    type_into(name, "Old Watch")
    assert key("Tab") is names
    type_into(names, "The Tower")
    assert key("Tab") is summary
    type_into(summary, "Burnt.")
    assert key("Tab") is not summary
    assert contents(dialog) == ("Old Watch", "The Tower", "Burnt.")
    assert {place, name, names, summary, add, close} <= set(tabbed_through())

    for target in (name, names, add, summary):
        target.setFocus()
        assert message_box(lambda: key("Return"), lambda box: None) == 0
        assert dialog.isVisible()
        assert files_under(camp.dir / "memory") == before
    typed = contents(dialog)

    assert message_box(lambda: key("Escape"), answer_close(False)) == 1
    assert dialog.isVisible() and contents(dialog) == typed
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible() and contents(dialog) == typed

    name.selectAll()
    type_into(name, "<b>x</b>")
    add.setFocus()
    add.click()
    qt_app.processEvents()

    refusal = ('"<b>x</b>" already belongs to <b>x</b> (place). To write more about it, close this and open '
               "that entry. If you mean something else, use a name that tells them apart.")
    assert refusal in shown_texts(dialog)
    assert assert_markup_is_plain(dialog)
    assert dialog.isVisible() and qt_app.focusWidget() is name
    assert contents(dialog) == ("<b>x</b>", *typed[1:])

    name.selectAll()
    type_into(name, "Old Watch")
    names.selectAll()
    type_into(names, "<b>x</b>")
    add.setFocus()
    add.click()
    qt_app.processEvents()

    assert qt_app.focusWidget() is names
    assert files_under(camp.dir / "memory") == before
    assert message_box(close.click, answer_close(True)) == 1
    assert not dialog.isVisible()
