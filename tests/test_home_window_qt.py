import time

import pytest
from home_fakes import HOME_BF, JF_ROWS, NO_CAMPAIGN, HomeRig, texts_of, write_pf
from qt_fakes import body_font, qt_application

pytest.importorskip("PySide6")

TABS = ["Home", "Process", "Campaign"]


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
def shown(qt_app):
    windows = []

    def show(window):
        windows.append(window)
        window.timer.stop()
        window.resize(1280, 720)
        window.show()
        qt_app.processEvents()
        return window

    yield show
    for window in windows:
        window.timer.stop()
        window.close()


@pytest.fixture
def build(tmp_path, shown):
    def make(**kwargs):
        rig = HomeRig(tmp_path, **kwargs)
        return rig, shown(rig.window())
    return make


def tick(window):
    window.timer.timeout.emit()


def select_tab(window, title):
    for index in range(window.tabs.count()):
        if window.tabs.tabText(index) == title:
            window.tabs.setCurrentIndex(index)
            return
    raise AssertionError(f"no tab {title!r}")


def current_tab(window):
    return window.tabs.tabText(window.tabs.currentIndex())


def visible_lists(window):
    from PySide6.QtWidgets import QListWidget
    return [lst for lst in window.home.findChildren(QListWidget) if lst.isVisibleTo(window.home)]


def home_list(window):
    lists = visible_lists(window)
    assert len(lists) == 1
    return lists[0]


def home_rows(window):
    return [lst.item(i).text() for lst in visible_lists(window) for i in range(lst.count())]


def role_labels(window, role):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in window.home.findChildren(QLabel)
            if label.property("role") == role and label.isVisibleTo(window.home)]


def start_through_the_button(window):
    window.record.click()
    tick(window)


def test_the_window_opens_on_home_with_its_title_and_rows_and_the_tabs_in_order(build):
    rig, window = build()
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == TABS
    assert current_tab(window) == "Home"
    assert role_labels(window, "title") == ["Camp"]
    assert home_rows(window) == texts_of(HOME_BF)


@pytest.mark.parametrize("tab", TABS)
def test_the_record_button_sits_outside_the_tabs_and_shows_process_then_starts_one_recording_from_any_tab(build, tab):
    rig, window = build()
    select_tab(window, tab)
    assert window.record.isVisible() is True
    assert window.record.text() == "Record new session"
    assert window.record.isEnabled() is True
    assert window.tabs.isAncestorOf(window.record) is False

    window.record.click()

    assert current_tab(window) == "Process"
    assert rig.vm.is_recording() is True
    assert (rig.starts, rig.stops) == (1, 0)


def test_while_recording_the_button_reads_go_to_recording_and_only_shows_process_never_stopping(build):
    rig, window = build()
    start_through_the_button(window)
    assert window.record.text() == "Go to recording"
    assert window.record.isEnabled() is True

    select_tab(window, "Home")
    window.record.click()

    assert current_tab(window) == "Process"
    assert rig.vm.is_recording() is True
    assert (rig.starts, rig.stops) == (1, 0)


def test_a_recording_started_elsewhere_while_home_shows_brings_process_forward_on_the_next_tick(build):
    rig, window = build()
    assert current_tab(window) == "Home"
    rig.vm.request_start(time.monotonic())
    tick(window)
    assert rig.vm.is_recording() is True
    assert current_tab(window) == "Process"


def test_with_no_campaign_picked_home_asks_for_one_and_the_button_is_off_until_one_is_chosen(build):
    rig, window = build(others=("Other",), select=None)
    assert window.record.isEnabled() is False
    assert role_labels(window, "empty") == [NO_CAMPAIGN]
    assert home_rows(window) == []

    rig.vm.select_campaign("Camp")
    tick(window)

    assert home_rows(window) == texts_of(HOME_BF)
    assert role_labels(window, "empty") == []
    assert window.record.isEnabled() is True


def test_returning_to_home_rereads_the_campaign_file_without_a_campaign_change(build, qt_app):
    rig, window = build()
    assert "Eve plays Moss" not in home_rows(window)
    select_tab(window, "Process")
    write_pf(rig.campaign, {"Dee": "", "Eve": "Moss"})
    select_tab(window, "Home")
    qt_app.processEvents()
    assert "Eve plays Moss" in home_rows(window)


def test_the_button_carries_the_record_role_and_goes_quiet_on_process_and_while_recording_but_not_on_the_others(
        tmp_path, shown):
    def quiet(window):
        return window.record.property("quiet")

    rig = HomeRig(tmp_path / "with-home")
    window = shown(rig.window())
    assert window.record.property("role") == "record"
    assert quiet(window) is False

    select_tab(window, "Process")
    assert quiet(window) is True
    select_tab(window, "Campaign")
    assert quiet(window) is False

    start_through_the_button(window)
    select_tab(window, "Home")
    tick(window)
    assert window.record.text() == "Go to recording"
    assert quiet(window) is True

    other = HomeRig(tmp_path / "without-home")
    bare = shown(other.window(home=False))
    assert bare.record.property("role") == "record"
    assert current_tab(bare) == "Process"
    assert quiet(bare) is True


@pytest.mark.parametrize("fixture, rows", [
    pytest.param("bf", HOME_BF, id="party-and-briefing"),
    pytest.param("jf", JF_ROWS, id="party-and-a-notice"),
])
def test_each_home_row_keeps_its_text_alignment_and_kind_and_fonts_by_kind_and_a_click_changes_nothing(
        tmp_path, shown, qt_app, fixture, rows):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtTest import QTest

    from app.encyclopedia_delegate import ALIGNMENT_ROLE, KIND_ROLE
    from app.theme import TYPE, resolve_fonts

    body_font()
    heading_family = resolve_fonts(QFontDatabase.families())["heading"]
    assert heading_family
    rig = HomeRig(tmp_path, fixture=fixture)
    window = shown(rig.window())
    lst = home_list(window)
    assert lst.count() == len(rows)
    for i, (text, alignment, kind) in enumerate(rows):
        item = lst.item(i)
        font = item.font()
        assert item.text() == text
        assert item.data(ALIGNMENT_ROLE) == alignment, text
        assert item.data(KIND_ROLE) == kind, text
        assert font.underline() is False, text
        if kind == "heading":
            assert font.bold() is True, text
            assert font.pointSize() == TYPE["subheading"][1], text
            assert font.family() == heading_family, text
        else:
            assert font.bold() is False, text

    before = rig.home_vm.state()
    for i in range(lst.count()):
        lst.scrollToItem(lst.item(i))
        qt_app.processEvents()
        QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=lst.visualItemRect(lst.item(i)).center())
        assert lst.selectedItems() == []
    assert rig.home_vm.state() == before
    assert current_tab(window) == "Home"


def test_the_home_list_is_its_own_entries_painter_with_the_encyclopedia_lists_scroll_and_wrap_settings(build):
    from PySide6.QtCore import Qt

    from app.encyclopedia_delegate import EntriesDelegate
    _rig, window = build()
    lst = home_list(window)
    assert isinstance(lst.itemDelegate(), EntriesDelegate)
    assert lst.itemDelegate() is not window.encyclopedia.entries.itemDelegate()
    assert lst.itemDelegate() is not window.encyclopedia.lines.itemDelegate()
    assert lst.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert lst.verticalScrollBarPolicy() == window.encyclopedia.lines.verticalScrollBarPolicy()
    assert lst.wordWrap() is True
    assert lst.textElideMode() == Qt.TextElideMode.ElideNone


@pytest.mark.parametrize("fixture, rows", [
    pytest.param("bf", HOME_BF, id="party-and-briefing"),
    pytest.param("jf", JF_ROWS, id="party-and-a-notice"),
])
def test_headings_and_notices_get_eight_pixels_above_unless_first_and_plain_rows_get_none(
        tmp_path, shown, fixture, rows):
    from PySide6.QtWidgets import QStyleOptionViewItem

    from app.encyclopedia_delegate import EntriesDelegate
    from app.theme import SPACING
    rig = HomeRig(tmp_path, fixture=fixture)
    window = shown(rig.window())
    lst = home_list(window)
    delegate = lst.itemDelegate()
    kinds = rig.home_vm.state().line_kinds
    assert kinds == tuple(row[2] for row in rows)
    assert lst.count() == len(kinds)
    option = QStyleOptionViewItem()
    option.font = lst.font()
    for i, kind in enumerate(kinds):
        index = lst.model().index(i, 0)
        extra = delegate.sizeHint(option, index).height() - EntriesDelegate.sizeHint(delegate, option, index).height()
        expected = SPACING["sm"] if kind in ("heading", "note") and i > 0 else 0
        assert extra == expected, (i, lst.item(i).text(), kind)
