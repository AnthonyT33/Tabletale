"""The status and summary dialog on screen: getting there and back, a refused save, closing and the keyboard."""
import pytest
from encyclopedia_fakes import write_log
from memory_edit_fakes import NOW, RANDY, JobSwitch, entry, files_under, fixture_h, randy
from memory_fakes import S
from memory_map_fakes import lg
from memory_select_fakes import ent, write_store
from test_memory_edit_qt import (answer_close, assert_markup_is_plain, button, click_row,
                                 close_without_being_asked, key, message_box, qt_app, run_the_app,  # noqa: F401
                                 show, tabbed_through, texts, through_the_dialog, type_into,  # noqa: F401
                                 visible)

pytest.importorskip("PySide6")

EDIT = "Edit summary…"
FIRE, SEEN, CAPTAIN = "Missing since the fire", "Seen in Harrowgate", "A captain."
CHANGED = ("This changed since you opened it, so nothing was saved. The saved text is next to yours. Press "
           "Save to keep yours.")


def boxes(dialog):
    """The visible editable boxes from top to bottom: status, then summary."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QPlainTextEdit
    found = [w for w in visible(dialog, QPlainTextEdit) if not w.isReadOnly()]
    status, summary = sorted(found, key=lambda w: w.mapTo(dialog, QPoint(0, 0)).y())
    return status, summary


def saved_versions(dialog):
    from PySide6.QtWidgets import QPlainTextEdit
    return [w for w in visible(dialog, QPlainTextEdit) if w.isReadOnly()]


def labels(dialog):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in visible(dialog, QLabel)]


def replace_text(box, text):
    box.selectAll()
    type_into(box, text)


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(150):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the dialog never reached the expected state")


def open_dialog(show, root, job=None, **fields):  # noqa: F811
    from app.details_dialog import DetailsDialog
    from app.details_vm import DetailsViewModel
    camp = fixture_h(root, randy_entry=randy(**{"status": "Hurt.", "summary": "A smuggler.", **fields}))
    vm = DetailsViewModel(camp.dir, RANDY, busy=job or JobSwitch(), now=lambda: NOW)
    return camp, show(DetailsDialog(vm, None))


def test_a_status_written_from_the_entrys_page_shows_there_marked_when_the_dialog_closes(
        tmp_path, qt_app, monkeypatch):  # noqa: F811
    def write_status(dialog):
        assert dialog.windowTitle() == "Status and summary of Randy"
        status, summary = boxes(dialog)
        assert (status.toPlainText(), summary.toPlainText()) == ("Hurt.", "A smuggler.")
        replace_text(status, FIRE)
        button(dialog, "Save").click()
        assert "Written by hand" in labels(dialog)
        close_without_being_asked(dialog)

    def body(window):
        campaign = tmp_path / "data" / "Camp"
        write_store(campaign, [ent(RANDY, "Randy", status="Hurt.", summary="A smuggler.", first_seen=S)])
        write_log(campaign, lg(S, "Arrived.", created=(RANDY,)))
        panel = window.encyclopedia
        window.vm.select_campaign("Camp")
        window.tabs.setCurrentWidget(panel)
        qt_app.processEvents()
        click_row(panel.entries, "Randy")
        qt_app.processEvents()
        edit, facts = button(panel, EDIT), button(panel, "Edit facts…")
        assert (edit.toolTip(), edit.accessibleDescription()) == (("Edit the status and summary",) * 2)
        assert edit.x() < facts.x()

        through_the_dialog(window, EDIT, write_status)
        qt_app.processEvents()

        assert window.tabs.currentWidget() is panel
        assert panel.page_title.text() == "Randy"
        assert f"Status: {FIRE} (written by hand)" in texts(panel.lines)
        assert "Summary: A smuggler." in texts(panel.lines)

    campaign = run_the_app(monkeypatch, tmp_path, body)

    assert entry(campaign).status == FIRE


def test_a_job_that_changed_the_texts_is_shown_beside_the_typed_one_before_it_is_replaced(
        tmp_path, qt_app, show):  # noqa: F811
    from PySide6.QtCore import QPoint
    job = JobSwitch()
    camp, dialog = open_dialog(show, tmp_path, job)
    status, summary = boxes(dialog)
    assert button(dialog, "Save").isEnabled() is False
    replace_text(status, "Mine.")
    job.running = True
    wait_until(lambda: not button(dialog, "Save").isEnabled())
    write_store(camp.dir, [randy(status=SEEN, summary=CAPTAIN)])
    job.running = False

    wait_until(lambda: summary.toPlainText() == CAPTAIN and button(dialog, "Save").isEnabled())
    assert status.toPlainText() == "Mine."
    assert saved_versions(dialog) == []
    before = files_under(camp.dir / "memory")

    button(dialog, "Save").click()
    qt_app.processEvents()

    assert files_under(camp.dir / "memory") == before
    assert CHANGED in labels(dialog)
    (newer,) = saved_versions(dialog)
    assert newer.toPlainText() == SEEN

    def corner(widget):
        return widget.mapTo(dialog, QPoint(0, 0))

    assert corner(newer).x() >= corner(status).x() + status.width()
    assert corner(newer).y() == corner(status).y()

    button(dialog, "Save").click()
    qt_app.processEvents()

    assert (entry(camp.dir).status, entry(camp.dir).summary) == ("Mine.", CAPTAIN)
    assert saved_versions(dialog) == []
    assert "Saved." in labels(dialog)
    close_without_being_asked(dialog)


def test_unsaved_text_is_asked_about_return_never_saves_and_tab_reaches_everything(
        tmp_path, qt_app, show):  # noqa: F811
    camp, dialog = open_dialog(show, tmp_path, status="<b>x</b>")
    status, summary = boxes(dialog)
    save, close = button(dialog, "Save"), button(dialog, "Close")
    before = files_under(camp.dir / "memory")
    assert status.toPlainText() == "<b>x</b>"
    assert_markup_is_plain(dialog)
    assert qt_app.focusWidget() is status

    assert key("Tab") is summary
    type_into(summary, " More.")
    typed = summary.toPlainText()
    assert key("Tab") is not summary
    assert summary.toPlainText() == typed
    assert {status, summary, save, close} <= set(tabbed_through())

    for target in (status, summary, save):
        target.setFocus()
        assert message_box(lambda: key("Return"), lambda box: None) == 0
        assert dialog.isVisible()
        assert files_under(camp.dir / "memory") == before
    typed = (status.toPlainText(), summary.toPlainText())

    assert message_box(lambda: key("Escape"), answer_close(False)) == 1
    assert dialog.isVisible() and (status.toPlainText(), summary.toPlainText()) == typed
    assert message_box(dialog.close, answer_close(False)) == 1
    assert dialog.isVisible() and (status.toPlainText(), summary.toPlainText()) == typed
    assert message_box(close.click, answer_close(True)) == 1
    assert not dialog.isVisible()
    assert files_under(camp.dir / "memory") == before
