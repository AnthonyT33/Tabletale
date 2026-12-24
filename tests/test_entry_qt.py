"""The Rename or delete dialog on screen: getting there and back, closing and the keyboard."""
import pytest
from encyclopedia_fakes import write_log
from memory_edit_fakes import MILL, NOW, JobSwitch, app_dir, store_of
from memory_entry_fakes import VARR, fixture_v, memory_bytes, varr
from memory_fakes import S
from memory_map_fakes import lg
from memory_select_fakes import ent, write_store
from test_memory_edit_qt import (answer_close, assert_markup_is_plain, button, click_row, key, message_box,
                                 qt_app, run_the_app, show, tabbed_through, through_the_dialog,  # noqa: F401
                                 type_into, visible)

pytest.importorskip("PySide6")

OPEN = "Rename or delete…"
KINDS = ("Person", "Place", "Faction", "Item", "Plot thread")


def name_box(dialog):
    from PySide6.QtWidgets import QLineEdit
    (found,) = [w for w in visible(dialog, QLineEdit) if w.accessibleName() == "Name"]
    return found


def radios(dialog):
    from PySide6.QtWidgets import QRadioButton
    found = {r.text(): r for r in visible(dialog, QRadioButton)}
    return [found[text] for text in KINDS]


def keep_old(dialog):
    from PySide6.QtWidgets import QCheckBox
    (found,) = [w for w in visible(dialog, QCheckBox) if w.text() == "Keep the old name as another name"]
    return found


@pytest.mark.parametrize("among_others", [True, False], ids=["among-others", "the-only-entry"])
def test_an_entry_renamed_and_then_deleted_from_its_page_leaves_the_keyboard_somewhere_visible(
        tmp_path, qt_app, monkeypatch, among_others):  # noqa: F811
    def rename(dialog):
        assert dialog.windowTitle() == "Rename or delete: Varr"
        assert name_box(dialog).text() == "Varr"
        assert radios(dialog)[0].isChecked()
        name_box(dialog).selectAll()
        type_into(name_box(dialog), "Vahr")
        keep_old(dialog).click()
        button(dialog, "Save").click()
        assert not dialog.isVisible()

    def delete(dialog):
        def confirm(box):
            button(box, "Delete the entry").click()

        assert message_box(button(dialog, "Delete…").click, confirm) == 1
        assert not dialog.isVisible()

    def body(window):
        campaign = tmp_path / "data" / "Camp"
        others = [ent(MILL, "The Mill")] if among_others else []
        write_store(campaign, [varr(links=()), *others])
        if among_others:
            write_log(campaign, lg(S, "Arrived.", created=(VARR, MILL)))
        panel = window.encyclopedia
        window.vm.select_campaign("Camp")
        window.tabs.setCurrentWidget(panel)
        qt_app.processEvents()
        click_row(panel.entries, "Varr")
        type_into(panel.search, "Varr")
        qt_app.processEvents()

        assert message_box(lambda: through_the_dialog(window, OPEN, rename), lambda box: None) == 0
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        assert panel.page_title.text() == "Vahr"
        assert panel.entries.currentItem().text().startswith("Vahr")
        assert window.focusWidget() is button(panel, OPEN)

        through_the_dialog(window, OPEN, delete)
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        rows = [panel.entries.item(i).text() for i in range(panel.entries.count())]
        assert not [row for row in rows if row.startswith("Vahr")]
        focused = window.focusWidget()
        assert focused is not None and focused.isVisible()
        if among_others:
            assert panel.page_title.text() == "New since last session"
            assert focused is panel.entries
        else:
            assert focused is button(panel, "Add an entry…")

    campaign = run_the_app(monkeypatch, tmp_path, body)

    assert VARR not in store_of(campaign).entities


def test_changes_are_asked_about_return_never_saves_or_deletes_and_markup_stays_text(
        tmp_path, qt_app, show):  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    from app.entry_dialog import EntryDialog
    from app.entry_vm import EntryViewModel
    markup = "<b>x</b>"
    camp = fixture_v(tmp_path, extra=[ent("place-b-x-b", markup)])
    dialog = show(EntryDialog(EntryViewModel(camp.dir, "place-b-x-b", app_dir=app_dir(tmp_path), busy=JobSwitch(),
                                             now=lambda: NOW), None))
    name = name_box(dialog)
    kinds = radios(dialog)
    delete, save, close = (button(dialog, text) for text in ("Delete…", "Save", "Close"))
    before = memory_bytes(camp.dir)

    assert dialog.windowTitle() == f"Rename or delete: {markup}"
    assert name.text() == markup
    assert qt_app.focusWidget() is name
    assert (name.cursorPosition(), name.hasSelectedText()) == (len(markup), False)
    assert not save.isEnabled()
    assert key("Tab") is kinds[1]
    assert key("Tab") is delete

    name.setFocus()
    name.end(False)
    type_into(name, "y")
    assert save.isEnabled()
    assert_markup_is_plain(dialog)
    assert key("Tab") is kinds[1]
    assert key("Right") is kinds[2] and kinds[2].isChecked()
    assert key("Left") is kinds[1] and kinds[1].isChecked()
    assert [key("Tab") for _ in range(4)] == [keep_old(dialog), delete, save, close]
    assert set(tabbed_through()) >= {name, kinds[1], keep_old(dialog), delete, save, close}

    for target in (name, save, delete):
        target.setFocus()
        assert message_box(lambda: key("Return"), lambda box: None) == 0
        assert dialog.isVisible()
        assert memory_bytes(camp.dir) == before

    assert message_box(lambda: key("Escape"), answer_close(False)) == 1
    assert dialog.isVisible() and name.text() == markup + "y"
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible() and name.text() == markup + "y"

    def keep_by_return(box):
        assert box.icon() == QMessageBox.Icon.NoIcon
        assert box.textFormat() == Qt.TextFormat.PlainText
        assert f'"{markup}"' in box.text().replace("\u200b", "")
        assert box.defaultButton().text() == "Keep it" and box.escapeButton().text() == "Keep it"
        key("Return")

    assert message_box(delete.click, keep_by_return) == 1
    assert dialog.isVisible() and name.text() == markup + "y"
    assert memory_bytes(camp.dir) == before

    assert message_box(close.click, answer_close(True)) == 1
    assert not dialog.isVisible()
    assert memory_bytes(camp.dir) == before
