import dataclasses
import math
from pathlib import Path

import pytest
from encyclopedia_fakes import (THORN, af_entities, af_hooks, af_log, bf_log, follow_by_text, loaded, write_bf,
                                write_ef, write_log)
from memory_select_fakes import S1, S4, align, ent, write_store
from qt_fakes import body_font, qt_application

pytest.importorskip("PySide6")

NARROW = 254
WIDE = 400
LONG_ENTRY = "Archmagus Perpetua Valdemar von Hohenzollern-Sigmaringen III"
SETTLE_MS = 3000
LINES_NARROW = 300
LINES_WIDE = 520
WORD_SIZES = (5, 3, 9, 12, 4, 7, 10, 6, 8, 11)


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


def write_campaign_with_long_name(root):
    long_entity = ent("person-long", LONG_ENTRY, alignment=align(("enemy", S1)))
    campaign = write_store(Path(root) / "data" / "Camp", (*af_entities(), long_entity), af_hooks())
    for entry in af_log():
        write_log(campaign, entry)
    return campaign


def make_panel(tmp_path):
    from app.encyclopedia_panel import EncyclopediaPanel
    from app.encyclopedia_vm import EncyclopediaViewModel
    vm = EncyclopediaViewModel()
    vm.load(write_campaign_with_long_name(tmp_path))
    panel = EncyclopediaPanel(vm)
    panel.entries.setFont(body_font())
    panel.resize(1000, 700)
    panel.show()
    return vm, panel


def settle(condition):
    from PySide6.QtTest import QTest
    waited = 0
    while not condition() and waited < SETTLE_MS:
        QTest.qWait(25)
        waited += 25
    return condition()


def fit_viewport(panel, target):
    from PySide6.QtWidgets import QApplication
    for _ in range(12):
        gap = target - panel.entries.viewport().width()
        if abs(gap) <= 1:
            break
        panel.resize(panel.width() + 3 * gap, panel.height())
        QApplication.processEvents()
    assert abs(panel.entries.viewport().width() - target) <= 8
    return panel.entries.viewport().width()


def row_option(panel):
    from PySide6.QtWidgets import QStyleOptionViewItem
    option = QStyleOptionViewItem()
    option.font = panel.entries.font()
    return option


def expected_height(panel, text, font):
    from PySide6.QtGui import QFontMetricsF

    from app.encyclopedia_delegate import wrap_row
    from app.theme import LIST_ITEM_PADDING
    available = panel.entries.viewport().width() - 2 * LIST_ITEM_PADDING[1]
    lines = len(wrap_row(text, font, available))
    return lines * math.ceil(QFontMetricsF(font).lineSpacing()) + 2 * LIST_ITEM_PADDING[0]


def hinted_height(panel, row):
    index = panel.entries.model().index(row, 0)
    return panel.entries.itemDelegate().sizeHint(row_option(panel), index).height()


def row_font(panel, row, link):
    font = panel.entries.font()
    font.setBold(not link)
    font.setUnderline(link)
    return font


def long_row(panel):
    texts = [panel.entries.item(i).text() for i in range(panel.entries.count())]
    return next(i for i, t in enumerate(texts) if t.startswith(LONG_ENTRY))


def test_both_lists_paint_their_own_rows_with_a_vertical_bar_always_on_and_no_horizontal_bar(qt_app, tmp_path):
    from PySide6.QtCore import Qt

    from app.encyclopedia_delegate import EntriesDelegate
    _vm, panel = make_panel(tmp_path)
    for widget in (panel.entries, panel.lines):
        assert isinstance(widget.itemDelegate(), EntriesDelegate)
        assert widget.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert widget.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        assert widget.textElideMode() == Qt.TextElideMode.ElideNone
        assert widget.wordWrap() is True
        assert widget.uniformItemSizes() is False
    assert panel.entries.itemDelegate() is not panel.lines.itemDelegate()


@pytest.mark.parametrize("target", [NARROW, WIDE])
def test_each_entries_row_is_sized_to_its_wrapped_lines_inside_the_padded_viewport(qt_app, tmp_path, target):
    vm, panel = make_panel(tmp_path)
    viewport = fit_viewport(panel, target)
    state = vm.state()
    assert panel.entries.count() == len(state.entries)
    for row, (text, link) in enumerate(zip(state.entries, state.entry_links)):
        index = panel.entries.model().index(row, 0)
        hint = panel.entries.itemDelegate().sizeHint(row_option(panel), index)
        assert hint.height() == expected_height(panel, text, row_font(panel, row, link)), text
        assert hint.width() <= viewport, text


def test_a_long_aligned_row_re_wraps_taller_when_the_list_narrows_without_reloading_the_view_model(qt_app, tmp_path):
    _vm, panel = make_panel(tmp_path)
    fit_viewport(panel, WIDE)
    row = long_row(panel)
    text = panel.entries.item(row).text()
    font = row_font(panel, row, True)
    wide_height = expected_height(panel, text, font)
    assert settle(lambda: panel.entries.visualItemRect(panel.entries.item(row)).height() == wide_height)

    fit_viewport(panel, NARROW)
    narrow_height = expected_height(panel, text, font)
    assert narrow_height > wide_height
    assert hinted_height(panel, row) == narrow_height
    assert settle(lambda: panel.entries.visualItemRect(panel.entries.item(row)).height() == narrow_height)


def test_a_row_is_measured_in_its_own_font_so_a_larger_bold_item_font_wraps_into_more_lines(qt_app, tmp_path):
    from PySide6.QtGui import QFont
    _vm, panel = make_panel(tmp_path)
    fit_viewport(panel, WIDE)
    row = long_row(panel)
    item = panel.entries.item(row)
    plain = expected_height(panel, item.text(), row_font(panel, row, True))
    big = QFont(panel.entries.font())
    big.setPointSize(panel.entries.font().pointSize() + 6)
    big.setBold(True)
    item.setFont(big)
    expected = expected_height(panel, item.text(), big)
    assert expected > plain
    assert hinted_height(panel, row) == expected


def long_summary():
    words, total, i = [], 0, 0
    while total < 260:
        size = WORD_SIZES[i % len(WORD_SIZES)]
        words.append("".join("abcdefghijklmnop"[(i * 5 + j * 3) % 16] for j in range(size)))
        total += size + 1
        i += 1
    return " ".join(words)


def make_briefing_panel(tmp_path):
    from app.encyclopedia_panel import EncyclopediaPanel
    from app.encyclopedia_vm import EncyclopediaViewModel
    log = tuple(dataclasses.replace(entry, summary=long_summary()) if entry.session == S4 else entry
                for entry in bf_log())
    vm = EncyclopediaViewModel()
    vm.load(write_bf(tmp_path, log=log))
    panel = EncyclopediaPanel(vm)
    panel.entries.setFont(body_font())
    panel.lines.setFont(body_font())
    panel.resize(1000, 700)
    panel.show()
    vm.open_entry(0)
    panel.refresh()
    assert vm.state().title == "Previously on"
    return vm, panel


def fit_lines_viewport(panel, target):
    from PySide6.QtWidgets import QApplication
    for _ in range(14):
        gap = target - panel.lines.viewport().width()
        if abs(gap) <= 1:
            break
        panel.resize(panel.width() + round(1.5 * gap) + (1 if gap > 0 else -1), panel.height())
        QApplication.processEvents()
    assert abs(panel.lines.viewport().width() - target) <= 8
    return panel.lines.viewport().width()


def lines_row_font(panel, link):
    font = panel.lines.font()
    font.setBold(False)
    font.setUnderline(link)
    return font


@pytest.mark.parametrize("target", [LINES_NARROW, LINES_WIDE])
def test_each_briefing_row_is_sized_to_its_wrapped_lines_and_the_page_list_never_shows_a_horizontal_bar(
        qt_app, tmp_path, target):
    from PySide6.QtGui import QFontMetricsF
    from PySide6.QtWidgets import QStyleOptionViewItem

    from app.encyclopedia_delegate import wrap_row
    from app.theme import LIST_ITEM_PADDING
    vm, panel = make_briefing_panel(tmp_path)
    viewport = fit_lines_viewport(panel, target)
    state = vm.state()
    assert panel.lines.count() == len(state.lines)
    assert max(len(text) for text in state.lines) >= 260
    available = viewport - 2 * LIST_ITEM_PADDING[1]
    for row, (text, link) in enumerate(zip(state.lines, state.line_links)):
        font = lines_row_font(panel, link)
        option = QStyleOptionViewItem()
        option.font = panel.lines.font()
        hint = panel.lines.itemDelegate().sizeHint(option, panel.lines.model().index(row, 0))
        wrapped = len(wrap_row(text, font, available))
        assert hint.height() == wrapped * math.ceil(QFontMetricsF(font).lineSpacing()) + 2 * LIST_ITEM_PADDING[0], text
        assert hint.width() <= viewport, text
    assert settle(lambda: not panel.lines.horizontalScrollBar().isVisible())
    assert not panel.lines.horizontalScrollBar().isVisible()


def test_every_row_of_both_lists_keeps_its_alignment_beside_its_text_for_the_painter(qt_app, tmp_path):
    from app.encyclopedia_delegate import ALIGNMENT_ROLE
    vm, panel = make_briefing_panel(tmp_path)
    state = vm.state()
    assert {"ally", "neutral", "enemy"} <= set(state.line_alignments)
    assert panel.lines.count() == len(state.lines)
    assert panel.entries.count() == len(state.entries)
    for row, alignment in enumerate(state.line_alignments):
        assert panel.lines.item(row).data(ALIGNMENT_ROLE) == alignment, state.lines[row]
    for row, alignment in enumerate(state.entry_alignments):
        assert panel.entries.item(row).data(ALIGNMENT_ROLE) == alignment, state.entries[row]


def test_opening_another_page_from_the_entries_list_starts_the_page_lines_list_at_the_top(qt_app, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    vm, panel = make_briefing_panel(tmp_path)
    panel.resize(1000, 260)
    bar = panel.lines.verticalScrollBar()
    assert settle(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum())
    assert bar.value() == bar.maximum() > 0
    briefing_title = vm.state().title
    panel.entries.scrollToItem(panel.entries.item(2))
    QTest.qWait(50)
    center = panel.entries.visualRect(panel.entries.model().index(2, 0)).center()
    QTest.mouseClick(panel.entries.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert vm.state().title != briefing_title
    assert panel.page_title.text() == vm.state().title
    assert bar.value() == 0


def spied_vm(campaign):
    """A loaded view model whose `open_entry` and `set_tab` calls are recorded and then carried out."""
    vm = loaded(campaign)
    calls = {"open_entry": [], "set_tab": []}

    def spy(name):
        original = getattr(vm, name)

        def call(*args):
            calls[name].append(args)
            return original(*args)
        setattr(vm, name, call)
    for name in calls:
        spy(name)
    return vm, calls


def shown_panel(vm, height=700):
    from app.encyclopedia_panel import EncyclopediaPanel
    panel = EncyclopediaPanel(vm)
    panel.entries.setFont(body_font())
    panel.resize(1000, height)
    panel.show()
    return panel


def chips(panel):
    from PySide6.QtWidgets import QPushButton
    found = [b for b in panel.findChildren(QPushButton) if b.property("role") == "chip"]
    return sorted(found, key=lambda b: (b.mapTo(panel, b.rect().topLeft()).y(),
                                        b.mapTo(panel, b.rect().topLeft()).x()))


def new_button(panel):
    from PySide6.QtWidgets import QPushButton

    from app.messages import MESSAGES
    return next(b for b in panel.findChildren(QPushButton) if b.text() == MESSAGES["encyclopedia_new_button"])


def click(widget, pos=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=pos) if pos is not None else QTest.mouseClick(
        widget, Qt.MouseButton.LeftButton)


def assert_chips_match(panel, state):
    found = chips(panel)
    assert [b.text() for b in found] == list(state.tabs)
    assert [b.isChecked() for b in found] == [i == state.tab for i in range(len(state.tabs))]
    assert [bool(b.property("dimmed")) for b in found] == list(state.tab_dimmed)


def test_the_tab_row_shows_each_label_marks_the_current_and_dimmed_tabs_and_a_click_chooses_that_tab(
        qt_app, tmp_path):
    vm, calls = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm)
    assert len(chips(panel)) == 8
    assert_chips_match(panel, vm.state())

    click(chips(panel)[2])
    assert calls["set_tab"] == [(2,)]
    assert vm.state().tab == 2
    assert_chips_match(panel, vm.state())
    assert [panel.entries.item(i).text() for i in range(panel.entries.count())] == list(vm.state().entries)

    vm.set_query("vael")
    panel.refresh()
    state = vm.state()
    assert any(state.tab_dimmed)
    assert_chips_match(panel, state)

    bf_vm, _ = spied_vm(write_bf(tmp_path / "bf"))
    bf_panel = shown_panel(bf_vm)
    assert [bool(b.property("dimmed")) for b in chips(bf_panel)] == [False, False, False, False, True, True,
                                                                     False, False]
    assert_chips_match(bf_panel, bf_vm.state())


def test_the_entries_list_selects_and_scrolls_to_the_open_page_without_ever_opening_it(qt_app, tmp_path):
    from PySide6.QtTest import QTest
    vm, calls = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm, height=380)
    assert panel.entries.currentRow() == -1

    def check():
        panel.refresh()
        selected = vm.state().selected
        assert panel.entries.currentRow() == selected
        if selected >= 0:
            item = panel.entries.item(selected)
            assert settle(lambda: panel.entries.viewport().rect().contains(panel.entries.visualItemRect(item)))
        else:
            assert panel.entries.currentItem() is None

    panel.entries.scrollToItem(panel.entries.item(6))
    QTest.qWait(50)
    click(panel.entries.viewport(), panel.entries.visualItemRect(panel.entries.item(6)).center())
    assert calls["open_entry"] == [(6,)]
    assert vm.state().title == "Thornwick"
    assert panel.entries.currentRow() == 6

    follow_by_text(vm, "Lord Vael rules Thornwick")
    check()
    follow_by_text(vm, "Zoë distrusts Lord Vael")
    check()
    follow_by_text(vm, f"First seen: {S1}")
    assert vm.state().selected == 19
    check()
    vm.back()
    assert vm.state().selected == 4
    check()
    vm.set_tab(2)
    assert vm.state().selected == -1
    check()
    vm.set_query("zoe")
    assert vm.state().selected == 1
    check()
    assert calls["open_entry"] == [(6,)]


def test_the_new_since_last_session_button_follows_the_log_and_reopens_the_landing(qt_app, tmp_path):
    vm, _ = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm)
    button = new_button(panel)
    assert button.isEnabled() is vm.state().new_enabled is True
    vm.open_entry(6)
    panel.refresh()
    assert vm.state().title == "Thornwick"
    assert panel.entries.currentRow() == 6
    click(button)
    assert vm.state().title == "New since last session"
    assert panel.page_title.text() == "New since last session"
    assert panel.entries.currentRow() == -1
    assert not panel.entries.selectedItems()

    solo, _ = spied_vm(write_store(tmp_path / "data" / "Solo", [ent(THORN, "Thornwick")]))
    solo_panel = shown_panel(solo)
    assert solo.state().new_enabled is False
    assert new_button(solo_panel).isEnabled() is False


SHORT_PANEL = 200


def scroll_to_bottom(panel):
    bar = panel.entries.verticalScrollBar()
    assert settle(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum())
    assert bar.value() == bar.maximum() > 0
    return bar


def test_choosing_another_tab_opens_its_list_scrolled_to_the_top_not_part_way_down(qt_app, tmp_path):
    from PySide6.QtTest import QTest
    vm, _ = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm, height=SHORT_PANEL)
    bar = scroll_to_bottom(panel)
    previous = bar.value()

    click(chips(panel)[1])
    QTest.qWait(100)
    state = vm.state()
    assert state.tab == 1
    assert state.selected == -1
    assert panel.entries.currentRow() == -1
    assert bar.maximum() > 0
    assert bar.maximum() < previous
    assert bar.value() == 0


def test_a_search_that_rebuilds_the_list_with_no_selected_row_shows_it_from_the_top(qt_app, tmp_path):
    from PySide6.QtTest import QTest
    vm, _ = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm, height=SHORT_PANEL)
    bar = scroll_to_bottom(panel)

    vm.set_query("a")
    panel.refresh()
    QTest.qWait(100)
    assert vm.state().selected == -1
    assert 0 < panel.entries.count() < 20
    assert bar.maximum() > 0
    assert bar.value() == 0


def test_a_followed_link_into_another_tab_still_scrolls_its_row_into_view_from_a_scrolled_list(qt_app, tmp_path):
    from PySide6.QtTest import QTest
    vm, _ = spied_vm(write_ef(tmp_path))
    panel = shown_panel(vm, height=SHORT_PANEL)
    scroll_to_bottom(panel)
    vm.open_entry(6)
    panel.refresh()
    QTest.qWait(50)

    follow_by_text(vm, "Lord Vael rules Thornwick")
    panel.refresh()
    selected = vm.state().selected
    assert selected >= 0
    assert panel.entries.currentRow() == selected
    item = panel.entries.item(selected)
    assert settle(lambda: panel.entries.viewport().rect().contains(panel.entries.visualItemRect(item)))


def back_button(panel):
    from PySide6.QtWidgets import QPushButton

    from app.messages import MESSAGES
    return next(b for b in panel.findChildren(QPushButton) if b.text() == MESSAGES["encyclopedia_back"])


@pytest.mark.parametrize("width", [0, 700, 1000])
def test_back_sits_at_the_left_edge_of_the_page_column_when_no_page_title_shows(qt_app, tmp_path, width):
    from PySide6.QtWidgets import QApplication

    from app.messages import MESSAGES
    vm, _ = spied_vm(write_store(tmp_path / "data" / "NoLog", [ent(THORN, "Thornwick")]))
    panel = shown_panel(vm)
    panel.resize(max(width, panel.minimumSizeHint().width()), 600)
    QApplication.processEvents()
    assert not panel.page_title.isVisible()
    assert panel.page_empty.text() == MESSAGES["encyclopedia_pick"]
    back = back_button(panel)
    column_left = panel.lines.mapTo(panel, panel.lines.rect().topLeft()).x()
    assert back.mapTo(panel, back.rect().topLeft()).x() == column_left
