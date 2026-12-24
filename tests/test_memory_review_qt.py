"""The review dialog on screen: getting there from the Campaign tab, the keyboard, and the answers that can't be undone."""
import sys
import time
from types import SimpleNamespace

import pytest
from auto_process_fakes import add_chunked
from memory_audit_helpers import person
from memory_review_fakes import (BUSY, MOONSHADE_LABEL, RANDY_LABEL, ROWS_EMPTY, ReviewRig, notes, snapshot,
                                 write_campaign, write_n)
from memory_select_fakes import S1, ent
from process_vm_fakes import FakeRunner
from qt_fakes import qt_application

pytest.importorskip("PySide6")

BUTTON = "Review suggestions…"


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


def open_dialog(rig, show):
    from app.memory_review_dialog import MemoryReviewDialog
    return show(MemoryReviewDialog(rig.open(), None))


def shown_of(dialog, kind):
    return [w for w in dialog.findChildren(kind) if w.isVisible()]


def labels(dialog):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in shown_of(dialog, QLabel)]


def button(dialog, text):
    from PySide6.QtWidgets import QPushButton
    (found,) = [b for b in shown_of(dialog, QPushButton) if b.text() == text]
    return found


def named_list(dialog, name):
    from PySide6.QtWidgets import QListWidget
    (found,) = [w for w in dialog.findChildren(QListWidget) if w.accessibleName() == name]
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


def radios(dialog):
    from PySide6.QtWidgets import QRadioButton
    return shown_of(dialog, QRadioButton)


def key(name, shift=False):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    modifier = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
    QTest.keyClick(QApplication.focusWidget(), getattr(Qt.Key, f"Key_{name}"), modifier)
    QApplication.processEvents()
    return QApplication.focusWidget()


def run_the_app(monkeypatch, tmp_path, body):
    """Start the real entry point over a temporary campaign and run `body(window)` where its event loop would."""
    import app.__main__ as entry
    data, settings = tmp_path / "data", tmp_path / "settings"
    data.mkdir()
    campaign = write_n(data / "Camp")
    add_chunked(campaign, "Old", 100)
    built, failures, runners = [], [], []

    def make_runner(*args, **kwargs):
        runners.append(FakeRunner())
        return runners[-1]

    class KeptWindow(entry.RecordingWindow):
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
            # a window closed during a run asks a modal question and would hang the test
            for runner in runners:
                runner.feed(finished=True)
            window.process_panel.vm.tick(time.monotonic())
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
            "startup_paths": lambda *a: (data, settings), "ProcessRunner": make_runner,
            "_update_wiring": lambda s: SimpleNamespace(available=lambda: False, start=lambda: None,
                                                        tick=lambda idle: None, state=lambda: None),
            "RecordingWindow": KeptWindow}.items():
        monkeypatch.setattr(entry, name, stand_in)
    assert entry.main() == 0
    if failures:
        raise failures[0]
    return campaign


def use_the_review(window, act):
    """Press Review suggestions… and run `act(dialog)` inside the dialog's own event loop."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPushButton
    done, failures, tries = [], [], []

    def poke():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            tries.append(1)
            if len(tries) < 200:
                QTimer.singleShot(20, poke)
            return
        try:
            act(dialog)
            done.append(True)
        except BaseException as failed:
            failures.append(failed)
        finally:
            dialog.close()
            if dialog.isVisible():
                dialog.done(0)

    (press,) = [b for b in window.encyclopedia.findChildren(QPushButton) if b.text() == BUTTON and b.isVisible()]
    QTimer.singleShot(0, poke)
    press.click()
    QApplication.processEvents()
    if failures:
        raise failures[0]
    assert done == [True]


@pytest.mark.parametrize("job", ["idle", "running"])
def test_the_campaign_tab_button_opens_the_review_and_a_merge_there_updates_the_tab(
        tmp_path, qt_app, monkeypatch, job):
    from PySide6.QtWidgets import QTabWidget

    def entries(window):
        return texts(window.encyclopedia.entries)

    def merge(dialog):
        assert dialog.windowTitle() == "Review suggestions: Camp"
        tabs = dialog.findChild(QTabWidget)
        assert [tabs.tabText(i) for i in range(tabs.count())] == ["Suggestions (0)", "Merge two entries"]
        assert ROWS_EMPTY in labels(dialog)
        tabs.setCurrentIndex(1)
        qt_app.processEvents()
        click_row(named_list(dialog, "First entry"), "Moonshade Man (")
        click_row(named_list(dialog, "Second entry"), "Randy (")
        if job == "running":
            assert BUSY in labels(dialog)
            assert button(dialog, "Merge…").isEnabled() is False
            return
        button(dialog, "Merge…").click()
        (checked,) = [r for r in radios(dialog) if r.isChecked()]
        assert checked.accessibleName() == RANDY_LABEL
        button(dialog, "Merge").click()
        assert any(text.startswith('Merged: "Moonshade Man') for text in labels(dialog))
        button(dialog, "Close").click()
        assert not dialog.isVisible()

    def body(window):
        window.vm.select_campaign("Camp")
        window.tabs.setCurrentWidget(window.encyclopedia)
        qt_app.processEvents()
        assert any(text.startswith("Moonshade Man") for text in entries(window))
        if job == "running":
            process = window.process_panel.vm
            process.tick(time.monotonic())
            process.select_session(0)
            process.start()
            assert process.running()

        use_the_review(window, merge)

        assert window.tabs.currentWidget() is window.encyclopedia
        assert any(text.startswith("Randy") for text in entries(window))
        still_listed = any(text.startswith("Moonshade Man") for text in entries(window))
        assert still_listed is (job == "running")

    campaign = run_the_app(monkeypatch, tmp_path, body)

    assert (campaign / "memory" / "entities" / "person-moonshade-man.toml").exists() is (job == "running")


def test_the_review_button_sits_beside_search_and_shows_only_when_a_review_can_be_opened(tmp_path, qt_app, show):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QPushButton

    from app.encyclopedia_panel import EncyclopediaPanel
    from app.encyclopedia_vm import EncyclopediaViewModel
    campaign = write_n(tmp_path / "Camp")

    def panel(vm):
        vm.load(campaign)
        widget = EncyclopediaPanel(vm)
        widget.resize(900, 500)
        return show(widget)

    without = panel(EncyclopediaViewModel())
    assert [b for b in shown_of(without, QPushButton) if b.text() == BUTTON] == []

    offering = panel(EncyclopediaViewModel(make_review=lambda campaign_dir: None))
    review = button(offering, BUTTON)

    def box(widget):
        return widget.mapTo(offering, QPoint(0, 0)), widget.width(), widget.height()

    (search_at, search_width, search_height), (at, _, height) = box(offering.search), box(review)
    assert at.x() >= search_at.x() + search_width
    assert abs((at.y() + height / 2) - (search_at.y() + search_height / 2)) <= 2
    offering.search.setFocus()
    assert key("Tab") is review
    assert key("Tab") is offering.new


def test_markup_in_a_name_shows_literally_and_the_keyboard_reaches_everything_without_merging_by_accident(
        tmp_path, qt_app, show):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QPlainTextEdit, QTabWidget
    rig = ReviewRig(tmp_path)
    name, other = "<b>x</b> & co", "<b>x</b> & cos"
    write_campaign(rig.campaign, [person("bx", name, first_seen=S1, facts=notes("Bx", 2, S1)),
                                  person("bxs", other, first_seen=S1, facts=notes("Bxs", 1, S1)),
                                  ent("item-brass-key", "Brass Key", first_seen=S1, facts=notes("Key", 1, S1))])
    before = snapshot(rig.campaign)

    def unchanged():
        return snapshot(rig.campaign) == before and rig.backups() == []

    def every_label_with_markup_is_plain(dialog):
        marked = [label for label in shown_of(dialog, QLabel) if "<b>" in label.text()]
        assert marked and all(label.textFormat() == Qt.TextFormat.PlainText for label in marked)

    dialog = open_dialog(rig, show)
    suggestions = named_list(dialog, "Suggestions")
    tabs = dialog.findChild(QTabWidget)
    assert qt_app.focusWidget() is suggestions
    assert suggestions.item(0).text() == (f'Possible: "{other}" may be the same person as "{name}": '
                                          f'"{other}" is spelled like "{name}".')
    key("Return")
    merge, not_same = button(dialog, "Merge…"), button(dialog, "Not the same")
    (details,) = shown_of(dialog, QPlainTextEdit)
    assert name in details.toPlainText()
    assert key("Tab") is merge
    assert key("Tab") is not_same
    key("Return")
    assert key("Tab") is details
    assert key("Tab") is button(dialog, "Close")
    assert dialog.isVisible() and suggestions.count() == 2 and unchanged()

    suggestions.setFocus()
    assert key("Backtab", shift=True) is tabs.tabBar()
    key("Right")
    assert tabs.currentIndex() == 1
    first, second = named_list(dialog, "First entry"), named_list(dialog, "Second entry")
    assert f"{name} (person, NPC; facts: 2)" in texts(first)
    key("Tab")
    assert key("Down") is first
    key("Tab")
    assert key("Down") is second
    every_label_with_markup_is_plain(dialog)
    assert key("Tab") is button(dialog, "Merge…")
    assert key("Tab") is button(dialog, "Close")
    key("Backtab", shift=True)
    key("Space")

    checked = qt_app.focusWidget()
    assert checked in radios(dialog) and checked.isChecked()
    assert sorted(r.accessibleName().split(" (")[0] for r in radios(dialog)) == [name, other]
    for radio in radios(dialog):
        assert "&" not in radio.text().replace("&&", "")
        assert radio.text().replace("&&", "&") == radio.accessibleName()
    every_label_with_markup_is_plain(dialog)
    key("Return")
    assert radios(dialog) and unchanged()
    assert key("Tab") is button(dialog, "Merge")
    key("Return")
    assert radios(dialog) and unchanged()
    assert key("Tab") is button(dialog, "Cancel")

    key("Escape")
    assert dialog.isVisible() and radios(dialog) == [] and tabs.currentIndex() == 1
    key("Escape")
    assert not dialog.isVisible()
    assert unchanged()

    again = open_dialog(rig, show)
    button(again, "Merge…").click()
    assert radios(again)
    again.close()
    assert not again.isVisible()
    assert unchanged()


def double_click(widget):
    """Press, release, then the second press as a double-click event and its release, as a mouse does."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    centre = QPointF(widget.rect().center())
    for kind, held in ((QEvent.Type.MouseButtonDblClick, Qt.MouseButton.LeftButton),
                       (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(widget, QMouseEvent(kind, centre, widget.mapToGlobal(centre),
                                                   Qt.MouseButton.LeftButton, held,
                                                   Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


def test_a_double_click_on_dismiss_answers_one_suggestion_only(tmp_path, qt_app, show):
    from PySide6.QtWidgets import QPushButton
    plain, clicks = show(QPushButton("plain")), []
    plain.clicked.connect(lambda: clicks.append(1))
    double_click(plain)
    assert len(clicks) == 2
    plain.hide()

    rig = ReviewRig(tmp_path)
    write_campaign(rig.campaign, [ent(f"item-{slug}", slug.title(), first_seen=S1, facts=notes(slug, 1, S1))
                                  for slug in ("anvil", "bell", "comb")])
    dialog = open_dialog(rig, show)
    suggestions = named_list(dialog, "Suggestions")
    rows = texts(suggestions)
    assert len(rows) == 3 and suggestions.currentRow() == 0

    dismiss = button(dialog, "Dismiss")
    double_click(dismiss)

    assert texts(suggestions) == rows[1:]
    assert suggestions.currentRow() == 0


def test_typing_in_a_filter_narrows_an_entry_list_without_changing_what_is_picked(tmp_path, qt_app, show):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QTabWidget
    rig = ReviewRig(tmp_path)
    write_n(rig.campaign)
    dialog = open_dialog(rig, show)
    dialog.findChild(QTabWidget).setCurrentIndex(1)
    qt_app.processEvents()
    boxes = sorted((w for w in shown_of(dialog, QLineEdit) if w.placeholderText() == "Type part of a name"),
                   key=lambda w: w.mapTo(dialog, w.rect().topLeft()).x())
    left, right = boxes
    first, second = named_list(dialog, "First entry"), named_list(dialog, "Second entry")
    merge = button(dialog, "Merge…")

    def listed(widget):
        return [widget.item(i).text() for i in range(widget.count()) if not widget.item(i).isHidden()]

    def type_over(box, text):
        box.selectAll()
        QTest.keyClick(box, Qt.Key.Key_Backspace)
        QTest.keyClicks(box, text)

    type_over(left, "  MOON ")
    assert listed(first) == [MOONSHADE_LABEL]
    click_row(first, "Moonshade Man (")
    assert f"Picked: {MOONSHADE_LABEL}" in labels(dialog)
    type_over(right, "ran")
    assert listed(second) == [RANDY_LABEL]
    assert merge.isEnabled() is False
    click_row(second, "Randy (")
    assert merge.isEnabled() is True

    type_over(left, "zzz")
    assert first.isVisible() is False
    assert "Nothing matches your search. Try fewer or shorter words." in labels(dialog)
    assert f"Picked: {MOONSHADE_LABEL}" in labels(dialog)
    assert merge.isEnabled() is True

    type_over(left, "")
    click_row(first, "Mother Vell (")
    assert right.text() == ""
