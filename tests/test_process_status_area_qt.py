import math

import pytest
from core.processing import STEPS
from process_vm_fakes import CANCELLED, DONE, Harness, stage, step
from qt_fakes import qt_application

pytest.importorskip("PySide6")

CACHED = [stage("mic", "cached"), stage("game", "cached"), stage("speakers", "cached")]
LONG_FOLDER = "The Lost Mines of Phandelver and the Curse of the Crimson Throne Campaign"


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
    raise AssertionError("the window never reached the expected state")


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def nothing_new_run(tmp_path, folder=LONG_FOLDER):
    h = Harness(tmp_path / folder)
    h.run("S3")
    h.finish(*CACHED, stage("render", "started"), stage("render", "done"), DONE)
    return h, message("process_nothing_new", folder=str(h.session_path("S3")))


def stop_runs_at_teardown(request, h):
    """A run still going when a test fails would make closing the window ask a modal question and hang."""
    def stop():
        from PySide6.QtTest import QTest
        if h.runners:
            h.runner.feed(CANCELLED, finished=True)
            QTest.qWait(300)

    request.addfinalizer(stop)


def build_window(tmp_path, shown, process_vm, *, banner):
    from PySide6.QtTest import QTest

    from app.theme import MIN_SIZES
    from app.viewmodel import RecordingViewModel
    from app.window import RecordingWindow

    def make_session(campaign_dir):
        raise OSError("disk unavailable")

    (tmp_path / "Data" / "Camp").mkdir(parents=True)
    vm = RecordingViewModel(tmp_path / "Data", tmp_path / "settings", make_session)
    vm.select_campaign("Camp")
    window = RecordingWindow(vm, process_vm=process_vm)
    window.resize(*MIN_SIZES["main"])
    shown(window)
    if banner:
        window.start.click()
        for _ in range(30):
            QTest.qWait(20)
            if window.banners.isVisible():
                break
        assert window.banners.isVisible() is True
        assert window.banners.heightForWidth(window.banners.width()) >= 2 * window.banners.fontMetrics().lineSpacing()
    return window


def line_height(label):
    from PySide6.QtGui import QFontMetricsF
    return math.ceil(QFontMetricsF(label.font()).lineSpacing())


def test_the_status_label_is_plain_wrapped_top_left_and_never_asks_for_width(tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QSizePolicy

    from app.process_panel import ProcessPanel
    panel = shown(ProcessPanel(Harness(tmp_path).vm))

    assert isinstance(panel.status, QLabel)
    assert panel.status.textFormat() == Qt.TextFormat.PlainText
    assert panel.status.wordWrap() is True
    assert panel.status.alignment() == Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
    assert panel.status.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored


def test_the_status_area_is_a_borderless_scroll_area_that_holds_the_status_label(tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy

    from app.process_panel import ProcessPanel
    panel = shown(ProcessPanel(Harness(tmp_path).vm))
    area = panel.status_area

    assert isinstance(area, QScrollArea)
    assert area.objectName() == "processStatus"
    assert area.widget() is panel.status
    assert area.widgetResizable() is True
    assert area.frameShape() == QFrame.Shape.NoFrame
    assert area.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert area.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Preferred
    assert area.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Ignored


def test_the_status_area_may_shrink_to_exactly_one_text_line(tmp_path, shown):
    from app.process_panel import ProcessPanel
    panel = shown(ProcessPanel(Harness(tmp_path).vm))

    assert panel.status_area.minimumHeight() == line_height(panel.status)
    assert panel.status_area.minimumHeight() > 0


def test_the_status_area_is_the_last_row_of_the_process_panel_and_takes_the_spare_height(tmp_path, shown):
    from app.process_panel import ProcessPanel
    panel = shown(ProcessPanel(Harness(tmp_path).vm))
    layout = panel.layout()
    last = layout.count() - 1

    assert layout.itemAt(last).widget() is panel.status_area
    assert layout.stretch(last) == 1
    assert [layout.stretch(i) for i in range(last)] == [0] * last


def test_the_main_window_card_gives_the_process_panel_all_the_height_with_no_spacer_after_it(tmp_path, shown):
    h = Harness(tmp_path)
    window = build_window(tmp_path, shown, h.vm, banner=False)
    panel = window.process_panel
    card_layout = panel.parentWidget().layout()

    assert card_layout.itemAt(card_layout.count() - 1).widget() is panel
    assert card_layout.stretch(card_layout.indexOf(panel)) == 1
    assert all(card_layout.itemAt(i).spacerItem() is None for i in range(card_layout.count()))


def test_tab_from_share_lands_on_the_status_area_while_it_scrolls(tmp_path, shown):
    from PySide6.QtCore import Qt
    h, expected = nothing_new_run(tmp_path)
    window = build_window(tmp_path, shown, h.vm, banner=True)
    panel = window.process_panel
    wait_until(lambda: panel.status.text() == expected)
    wait_until(lambda: panel.status_area.focusPolicy() == Qt.FocusPolicy.TabFocus)

    stop = panel.share_button.nextInFocusChain()
    for _ in range(200):
        if stop.focusPolicy() != Qt.FocusPolicy.NoFocus and stop.isVisible():
            break
        stop = stop.nextInFocusChain()

    assert stop is panel.status_area


@pytest.mark.parametrize("banner", [False, True], ids=["no-banner", "one-two-line-banner"])
def test_the_main_window_minimum_height_stays_at_the_table_value(tmp_path, shown, banner):
    from app.theme import MIN_SIZES
    h, _ = nothing_new_run(tmp_path)
    window = build_window(tmp_path, shown, h.vm, banner=banner)

    assert window.minimumSize().height() == MIN_SIZES["main"][1]


def test_a_long_outcome_at_the_minimum_window_with_a_banner_shows_two_lines_scrolls_and_can_be_tabbed_to(
        tmp_path, shown):
    from PySide6.QtCore import Qt
    h, expected = nothing_new_run(tmp_path)
    window = build_window(tmp_path, shown, h.vm, banner=True)
    panel = window.process_panel
    area = panel.status_area
    wait_until(lambda: panel.status.text() == expected)
    wait_until(lambda: area.verticalScrollBar().maximum() > 0)

    assert area.height() >= 2 * line_height(panel.status)
    assert area.verticalScrollBar().value() == 0
    assert area.focusPolicy() == Qt.FocusPolicy.TabFocus


def test_a_short_status_leaves_no_scroll_range_and_no_tab_stop(tmp_path, shown, request):
    from PySide6.QtCore import Qt
    h = Harness(tmp_path / LONG_FOLDER)
    stop_runs_at_teardown(request, h)
    h.pick("S3")
    window = build_window(tmp_path, shown, h.vm, banner=True)
    area = window.process_panel.status_area

    assert window.process_panel.status.text() == ""
    assert area.verticalScrollBar().maximum() == 0
    assert area.focusPolicy() == Qt.FocusPolicy.NoFocus

    h.run("S3")
    running = message("process_running", session="S3")
    wait_until(lambda: window.process_panel.status.text() == running)
    assert area.verticalScrollBar().maximum() == 0
    assert area.focusPolicy() == Qt.FocusPolicy.NoFocus
    h.finish(CANCELLED)
    wait_until(lambda: window.process_panel.status.text() == message("process_cancelled"))


def test_the_tab_stop_comes_and_goes_with_the_scroll_range_as_the_status_changes(tmp_path, shown, request):
    from PySide6.QtCore import Qt
    h, expected = nothing_new_run(tmp_path)
    stop_runs_at_teardown(request, h)
    window = build_window(tmp_path, shown, h.vm, banner=True)
    panel = window.process_panel
    area = panel.status_area
    wait_until(lambda: panel.status.text() == expected)
    wait_until(lambda: area.focusPolicy() == Qt.FocusPolicy.TabFocus)

    h.run("S4")
    wait_until(lambda: panel.status.text() == message("process_running", session="S4"))
    wait_until(lambda: area.focusPolicy() == Qt.FocusPolicy.NoFocus)
    assert area.verticalScrollBar().maximum() == 0

    h.finish(CANCELLED)
    wait_until(lambda: panel.status.text() == message("process_cancelled"))
    assert area.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_an_unchanged_status_does_not_snap_the_scroll_position_back_to_the_top_on_each_tick(tmp_path, shown):
    from PySide6.QtTest import QTest
    h, expected = nothing_new_run(tmp_path)
    window = build_window(tmp_path, shown, h.vm, banner=True)
    panel = window.process_panel
    bar = panel.status_area.verticalScrollBar()
    wait_until(lambda: panel.status.text() == expected)
    wait_until(lambda: bar.maximum() > 0)

    bar.setValue(bar.maximum())
    end = bar.value()
    QTest.qWait(400)

    assert end > 0
    assert bar.value() == end


STEP_IDS = ("starting",) + STEPS


def step_text(step_id):
    return message(f"process_step_{step_id}")


def test_the_activity_indicator_and_step_line_come_and_go_with_the_run_and_show_the_current_step(
        tmp_path, shown):
    from app.process_panel import ProcessPanel
    h = Harness(tmp_path)
    panel = shown(ProcessPanel(h.vm))

    assert panel.activity.maximum() > 0
    assert panel.activity.value() == 0
    assert panel.activity.isVisible() is False
    assert panel.step_line.text() == ""
    assert panel.step_line.isVisible() is False

    h.run("S3")
    wait_until(lambda: panel.step_line.text() == step_text("starting"))
    assert panel.activity.isVisible() is True
    assert (panel.activity.minimum(), panel.activity.maximum()) == (0, 0)
    assert panel.step_line.isVisible() is True

    h.runner.feed(step("transcribe_game"))
    wait_until(lambda: panel.step_line.text() == step_text("transcribe_game"))
    assert (panel.activity.minimum(), panel.activity.maximum()) == (0, 0)

    h.finish(DONE)
    wait_until(lambda: panel.activity.maximum() > 0)
    assert panel.activity.value() == 0
    assert panel.activity.isVisible() is False
    assert panel.step_line.text() == ""
    assert panel.step_line.isVisible() is False


def test_the_step_line_is_plain_unwrapped_never_asks_for_width_and_sits_above_the_status_area(tmp_path, shown):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QLabel, QProgressBar, QSizePolicy

    from app.process_panel import ProcessPanel
    h = Harness(tmp_path)
    panel = shown(ProcessPanel(h.vm))
    h.run("S3")
    h.runner.feed(step("write_transcript"))
    wait_until(lambda: panel.step_line.text() == step_text("write_transcript"))

    assert isinstance(panel.step_line, QLabel)
    assert isinstance(panel.activity, QProgressBar)
    assert panel.step_line.textFormat() == Qt.TextFormat.PlainText
    assert panel.step_line.wordWrap() is False
    assert panel.step_line.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
    for widget in (panel.activity, panel.step_line):
        assert widget.mapTo(panel, QPoint(0, 0)).y() + widget.height() <= panel.status_area.y()
    h.finish(CANCELLED)
    wait_until(lambda: panel.step_line.text() == "")


@pytest.mark.parametrize("banner", [False, True], ids=["no-banner", "one-two-line-banner"])
def test_a_running_main_window_keeps_the_table_minimum_height_and_shows_every_step_in_full_on_one_line(
        tmp_path, shown, request, banner):
    from app.theme import MIN_SIZES
    h = Harness(tmp_path)
    stop_runs_at_teardown(request, h)
    h.pick("S3")
    window = build_window(tmp_path, shown, h.vm, banner=banner)
    line = window.process_panel.step_line

    h.run("S3")
    wait_until(lambda: line.text() == step_text("starting"))
    assert window.minimumSize().height() == MIN_SIZES["main"][1]
    for current in ("starting", "write_transcript"):
        if current != "starting":
            h.runner.feed(step(current))
        wait_until(lambda: line.text() == step_text(current))
        assert line.isVisible() is True
        assert window.minimumSize().height() == MIN_SIZES["main"][1]
        for step_id in STEP_IDS:
            assert line.fontMetrics().horizontalAdvance(step_text(step_id)) <= line.width(), (current, step_id)
