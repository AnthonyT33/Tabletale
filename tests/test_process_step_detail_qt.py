import dataclasses

import pytest
from process_vm_fakes import CANCELLED, DONE, Harness, step, step_progress
from qt_fakes import qt_application

pytest.importorskip("PySide6")

SEG = "speakers_segmentation"
SUB_STEPS = (SEG, "speakers_counting", "speakers_embeddings", "speakers_grouping", "speakers_combining")
WIDEST_DETAILS = (("time_left_under_minute", {}), ("time_left_minute", {}), ("time_left_minutes", {"minutes": 55}),
                  ("time_left_hour", {}), ("time_left_hours", {"hours": 12}))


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


def test_the_step_detail_sits_after_the_step_line_shows_the_percent_as_plain_text_and_goes_with_the_run(
        tmp_path, shown):
    from PySide6.QtCore import QPoint, Qt

    from app.process_panel import ProcessPanel
    h = Harness(tmp_path)
    panel = shown(ProcessPanel(h.vm))

    assert panel.step_detail.isVisible() is False
    assert panel.step_detail.text() == ""

    h.run("S3")
    h.runner.feed(step("find_speakers"))
    wait_until(lambda: panel.step_line.text() == message("process_step_find_speakers"))
    assert panel.step_detail.isVisible() is False

    h.runner.feed(step(SEG), step_progress(1, 4))
    wait_until(lambda: panel.step_detail.text() == message("process_step_percent", percent=25))
    detail = panel.step_detail
    assert detail.isVisible() is True
    assert detail.textFormat() == Qt.TextFormat.PlainText
    assert detail.wordWrap() is False
    assert detail.mapTo(panel, QPoint(0, 0)).y() + detail.height() <= panel.status_area.y()
    assert detail.mapTo(panel, QPoint(0, 0)).x() >= panel.step_line.mapTo(panel, QPoint(0, 0)).x()

    h.runner.feed(DONE, finished=True)
    wait_until(lambda: panel.step_detail.text() == "")
    assert panel.step_detail.isVisible() is False


class ForcedStall:
    """The real view-model, with every state it reports forced to the given stall flag and status text."""

    def __init__(self, vm, stalled, status):
        self._vm, self.stalled, self.status = vm, stalled, status

    def __getattr__(self, name):
        return getattr(self._vm, name)

    def tick(self, now):
        return dataclasses.replace(self._vm.tick(now), stalled=self.stalled, status=self.status)


def test_the_status_line_has_an_alert_property_only_while_stalled_and_it_is_removed_not_set_to_false(
        tmp_path, shown):
    from app.process_panel import ProcessPanel
    warning = message("process_stalled", minutes=12)
    calm = message("process_running", session="S3")
    forced = ForcedStall(Harness(tmp_path).vm, False, calm)
    panel = shown(ProcessPanel(forced))
    assert b"alert" not in panel.status.dynamicPropertyNames()
    assert panel.status.property("alert") is None

    wait_until(lambda: panel.status.text() == calm)
    assert b"alert" not in panel.status.dynamicPropertyNames()
    assert panel.status.property("alert") is None

    forced.stalled, forced.status = True, warning
    wait_until(lambda: panel.status.text() == warning)
    assert panel.status.property("alert") is True

    forced.stalled, forced.status = False, calm
    wait_until(lambda: panel.status.text() == calm)
    assert b"alert" not in panel.status.dynamicPropertyNames()
    assert panel.status.property("alert") is None


@pytest.mark.parametrize("banner", [False, True], ids=["no-banner", "one-two-line-banner"])
def test_at_the_minimum_window_the_five_speaker_step_texts_and_the_widest_details_fit_and_the_height_is_unchanged(
        tmp_path, shown, request, banner):
    from app.theme import MIN_SIZES
    h = Harness(tmp_path)
    stop_runs_at_teardown(request, h)
    h.pick("S3")
    window = build_window(tmp_path, shown, h.vm, banner=banner)
    panel = window.process_panel

    h.run("S3")
    h.runner.feed(step(SEG), step_progress(1, 4))
    wait_until(lambda: panel.step_detail.text() == message("process_step_percent", percent=25))

    assert window.minimumSize().height() == MIN_SIZES["main"][1]
    for step_id in SUB_STEPS:
        shown_text = message(f"process_step_{step_id}")
        assert panel.step_line.fontMetrics().horizontalAdvance(shown_text) <= panel.step_line.width(), step_id
    for key, fields in WIDEST_DETAILS:
        widest = message("process_step_percent_left", percent=100, left=message(key, **fields))
        assert panel.step_detail.fontMetrics().horizontalAdvance(widest) <= panel.step_detail.width(), widest


def test_the_stall_warning_moves_the_status_text_twelve_pixels_in_while_stalled_and_not_otherwise_through_repeated_stalls(
        tmp_path, shown):
    from app.process_panel import ProcessPanel
    warning = message("process_stalled", minutes=12)
    calm = message("process_running", session="S3")
    forced = ForcedStall(Harness(tmp_path).vm, False, calm)
    panel = shown(ProcessPanel(forced))
    wait_until(lambda: panel.status.text() == calm)

    def inset():
        return panel.status.contentsMargins().left(), panel.status.contentsRect().left()

    assert inset() == (0, 0)
    for stalled, status, expected in [(True, warning, 12), (False, calm, 0), (True, warning, 12), (False, calm, 0)]:
        forced.stalled, forced.status = stalled, status
        wait_until(lambda: panel.status.text() == status)
        assert inset() == (expected, expected), (stalled, inset())
