import pytest
from process_vm_fakes import FakeRunner, Harness, label
from qt_fakes import qt_application
from session_tree import EXPECTED, add_session

pytest.importorskip("PySide6")

STATUSES = [status for _, status in EXPECTED]
TO_DO_STATUSES = [status for status in STATUSES if status != "done"]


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
    widgets = []

    def show(widget):
        widgets.append(widget)
        widget.show()
        qt_app.processEvents()
        return widget

    yield show
    for widget in widgets:
        for owner in (widget, getattr(widget, "process_panel", None)):
            timer = getattr(owner, "timer", None)
            if timer is not None:
                timer.stop()
        widget.close()


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the panel never reached the expected state")


def unprocessed_text(count):
    from app.messages import MESSAGES
    return MESSAGES["process_unprocessed_only"].format(count=count)


def build_panel(tmp_path, shown):
    from app.process_panel import ProcessPanel
    h = Harness(tmp_path)
    return h, shown(ProcessPanel(h.vm))


def icon_image(panel, row):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage
    icon = panel.sessions.itemIcon(row)
    assert icon.isNull() is False, row
    return icon.pixmap(QSize(16, 16)).toImage().convertToFormat(QImage.Format.Format_ARGB32)


def alpha_mask(image):
    return [image.pixelColor(x, y).alpha() for y in range(image.height()) for x in range(image.width())]


def differing(mask_a, mask_b):
    return sum(1 for a, b in zip(mask_a, mask_b, strict=True) if a != b)


def test_every_row_carries_a_mark_that_depends_on_its_status_only_and_the_four_marks_differ_in_shape(
        tmp_path, shown):
    h, panel = build_panel(tmp_path, shown)

    assert panel.sessions.count() == 8
    assert [panel.sessions.itemText(i) for i in range(8)] == [label(s, n) for n, s in EXPECTED]
    images = [icon_image(panel, i) for i in range(8)]
    by_status = {}
    for image, status in zip(images, STATUSES, strict=True):
        by_status.setdefault(status, []).append(image)
    for status, group in by_status.items():
        assert all(image == group[0] for image in group), status
    masks = {status: alpha_mask(group[0]) for status, group in by_status.items()}
    for status, mask in masks.items():
        assert max(mask) > 0, status
    names = sorted(masks)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            assert differing(masks[first], masks[second]) >= 8, (first, second)

    panel.filter_box.click()
    wait_until(lambda: panel.sessions.count() == 7)
    for row, status in enumerate(TO_DO_STATUSES):
        assert icon_image(panel, row) == by_status[status][0], (row, status)


def test_the_filter_box_shows_the_count_ticks_through_the_view_model_and_locks_while_a_run_is_going(
        tmp_path, shown):
    h, panel = build_panel(tmp_path, shown)

    assert panel.filter_box.text() == unprocessed_text(7)
    assert panel.filter_box.isChecked() is False
    assert panel.filter_box.isEnabled() is True

    panel.filter_box.click()
    wait_until(lambda: panel.sessions.count() == 7)
    assert panel.filter_box.isChecked() is True
    assert panel.filter_box.text() == unprocessed_text(7)

    panel.sessions.activated.emit(5)
    wait_until(lambda: panel.sessions.currentText() == label("partial", "S6"))

    panel.process.click()
    wait_until(lambda: panel.filter_box.isEnabled() is False)
    assert panel.filter_box.isChecked() is True
    assert h.runner.starts == [(h.session_path("S6"), h.settings_dir, False)]


def test_two_picks_in_a_row_with_the_box_ticked_land_on_the_rows_the_user_scrolled_to(
        tmp_path, shown, monkeypatch):
    import sys

    from process_vm_fakes import DONE
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, value, trace: errors.append(value))
    h, panel = build_panel(tmp_path, shown)
    panel.filter_box.click()
    wait_until(lambda: panel.sessions.count() == 7)
    panel.sessions.activated.emit(1)
    wait_until(lambda: panel.sessions.currentText() == label("new", "S3"))
    panel.process.click()
    wait_until(lambda: len(h.runners) == 1 and h.runner.starts)
    (h.session_path("S3") / "for_ai.md").write_bytes(b"x")
    h.runner.feed(DONE, finished=True)
    wait_until(lambda: panel.sessions.itemText(1) == label("done", "S3"))
    assert panel.sessions.count() == 7

    def combo_items():
        return [panel.sessions.itemText(i) for i in range(panel.sessions.count())]

    def shown_rows():
        return list(h.tick().sessions)

    panel.sessions.activated.emit(5)
    assert shown_rows() == [label(s, n) for n, s in EXPECTED if n not in ("S3", "S1")]
    assert combo_items() == shown_rows()
    assert panel.sessions.currentText() == label("partial", "S6")

    below = panel.sessions.currentIndex() + 1
    assert below < panel.sessions.count()
    expected_row = panel.sessions.itemText(below)
    panel.sessions.activated.emit(below)

    assert errors == []
    assert expected_row == label("partial", "S5")
    assert combo_items() == shown_rows()
    assert panel.sessions.currentText() == expected_row
    state = h.tick()
    assert state.sessions[state.selected] == expected_row


def test_the_filter_box_shares_the_heading_row_and_its_text_is_not_clipped_at_the_minimum_window(
        tmp_path, shown):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QLabel

    from app.theme import MIN_SIZES
    from app.process_vm import ProcessViewModel
    from app.viewmodel import RecordingViewModel
    from app.window import RecordingWindow

    campaign = tmp_path / "Data" / "Camp"
    campaign.mkdir(parents=True)
    for number in range(12):
        add_session(campaign, f"N{number:02d}", 100 + number)

    def no_session(_folder):
        raise OSError("not used")

    vm = RecordingViewModel(tmp_path / "Data", tmp_path / "settings", no_session)
    vm.select_campaign("Camp")
    process_vm = ProcessViewModel(tmp_path / "settings", FakeRunner, vm.campaign_dir, vm.is_recording)
    window = RecordingWindow(vm, process_vm=process_vm)
    window.resize(*MIN_SIZES["main"])
    shown(window)
    panel = window.process_panel
    wait_until(lambda: panel.filter_box.text() == unprocessed_text(12))

    heading = next(label_ for label_ in panel.findChildren(QLabel) if label_.text() == "Process a session")

    def vertical_span(widget):
        top = widget.mapTo(panel, QPoint(0, 0)).y()
        return top, top + widget.height()

    def overlaps(first, second):
        a, b = vertical_span(first), vertical_span(second)
        return max(a[0], b[0]) < min(a[1], b[1])

    assert panel.filter_box.isVisibleTo(window) is True
    assert overlaps(panel.filter_box, heading) or overlaps(panel.filter_box, panel.sessions)
    assert panel.filter_box.width() >= panel.filter_box.sizeHint().width()


def chime_box(panel):
    from PySide6.QtWidgets import QCheckBox

    from app.messages import MESSAGES
    boxes = [b for b in panel.findChildren(QCheckBox) if b.text() == MESSAGES["process_done_chime"]]
    assert len(boxes) == 1
    return boxes[0]


def saved_chime(h):
    from core.settings import load_settings
    return load_settings(h.settings_dir)["done_chime"]


def test_the_done_sound_box_starts_unchecked_saves_on_a_click_and_stays_usable_during_a_run(
        tmp_path, shown):
    h, panel = build_panel(tmp_path, shown)
    box = chime_box(panel)
    assert box.isChecked() is False

    box.click()
    wait_until(lambda: box.isChecked() is True)
    assert saved_chime(h) is True

    panel.process.click()
    wait_until(lambda: panel.filter_box.isEnabled() is False)
    assert box.isEnabled() is True
    box.click()
    wait_until(lambda: saved_chime(h) is False)
    wait_until(lambda: box.isChecked() is False)


def test_a_stored_on_setting_shows_a_checked_box_and_ticking_never_writes_it_back(
        tmp_path, shown, monkeypatch):
    from PySide6.QtTest import QTest

    from app.process_panel import ProcessPanel
    h = Harness(tmp_path, settings={"done_chime": True})
    calls = []
    monkeypatch.setattr(h.vm, "set_done_chime", lambda on: calls.append(on))
    panel = shown(ProcessPanel(h.vm))

    assert chime_box(panel).isChecked() is True
    QTest.qWait(400)
    assert chime_box(panel).isChecked() is True
    assert calls == []


def test_the_done_sound_box_is_a_tab_stop_with_the_tip_and_space_toggles_it(tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from app.messages import MESSAGES
    h, panel = build_panel(tmp_path, shown)
    box = chime_box(panel)

    assert box.focusPolicy() & Qt.FocusPolicy.TabFocus
    assert box.toolTip() == MESSAGES["process_done_chime_tip"]
    assert box.accessibleDescription() == MESSAGES["process_done_chime_tip"]

    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_Space)
    wait_until(lambda: saved_chime(h) is True)


def test_tab_walks_from_the_filter_box_to_the_picker_then_the_done_sound_box_then_process_now(
        tmp_path, shown):
    from PySide6.QtCore import Qt
    h, panel = build_panel(tmp_path, shown)
    box = chime_box(panel)
    wait_until(lambda: panel.filter_box.isEnabled() and panel.process.isEnabled())
    stops = [panel.filter_box, panel.sessions, box, panel.process]

    visited = []
    widget = panel.filter_box
    for _ in range(200):
        if widget in stops and widget not in visited:
            visited.append(widget)
        widget = widget.nextInFocusChain()
        while widget is not panel.filter_box and not (
                widget.focusPolicy() & Qt.FocusPolicy.TabFocus and widget.isVisible() and widget.isEnabled()):
            widget = widget.nextInFocusChain()
        if widget is panel.filter_box:
            break

    assert visited == stops
