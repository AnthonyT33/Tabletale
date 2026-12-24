import dataclasses

import pytest
from process_vm_fakes import CANCELLED, DONE, Harness, begin_relabel, progress, step
from qt_fakes import qt_application

pytest.importorskip("PySide6")

SIZE = "Campaign size: 5.2 GB"
TIME_LEFTS = (("time_left_under_minute", {}), ("time_left_minute", {}), ("time_left_minutes", {"minutes": 55}),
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


class Forced:
    """The real view-model with the given state fields overridden on every tick; the test may change them."""

    def __init__(self, vm, **fields):
        self._vm, self.fields = vm, fields

    def __getattr__(self, name):
        return getattr(self._vm, name)

    def tick(self, now):
        return dataclasses.replace(self._vm.tick(now), **self.fields)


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


def top_left(widget, panel):
    from PySide6.QtCore import QPoint
    return widget.mapTo(panel, QPoint(0, 0))


def button_geometry(panel):
    return tuple(value for button in (panel.reclaim_button, panel.share_button)
                 for value in (top_left(button, panel).x(), button.width()))


def test_the_whole_run_caption_takes_the_campaign_sizes_slot_while_a_run_goes_and_gives_it_back_afterwards(
        tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QSizePolicy

    from app.process_panel import ProcessPanel
    h = Harness(tmp_path)
    panel = shown(ProcessPanel(Forced(h.vm, campaign_size=SIZE)))
    wait_until(lambda: panel.campaign_size.text() == SIZE)
    assert panel.run_left.isVisible() is False
    assert panel.run_left.text() == ""
    assert panel.campaign_size.isVisible() is True

    h.run("S3")
    wait_until(lambda: panel.run_left.text() == message("process_run_estimating"))
    caption = panel.run_left
    assert caption.isVisible() is True
    assert caption.textFormat() == Qt.TextFormat.PlainText
    assert caption.wordWrap() is True
    assert caption.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
    assert panel.campaign_size.isVisible() is False

    h.finish(DONE)
    wait_until(lambda: panel.run_left.text() == "")
    assert panel.run_left.isVisible() is False
    assert panel.campaign_size.isVisible() is True
    assert panel.campaign_size.text() == SIZE


@pytest.mark.parametrize("quiet", [
    pytest.param("stalled", id="stalled"),
    pytest.param("stopping", id="stopping"),
    pytest.param("relabel", id="a-save-names-run"),
])
def test_an_empty_whole_run_caption_stays_in_the_storage_row_so_the_buttons_never_move(
        tmp_path, shown, request, quiet):
    h = Harness(tmp_path, naming=True)
    stop_runs_at_teardown(request, h)
    forced = Forced(h.vm, campaign_size=SIZE)
    h.pick("S3")
    window = build_window(tmp_path, shown, forced, banner=False)
    panel = window.process_panel
    h.run("S3")
    wait_until(lambda: panel.run_left.text() == message("process_run_estimating"))
    estimating_geometry = button_geometry(panel)

    if quiet == "relabel":
        h.finish(DONE)
        wait_until(lambda: panel.run_left.text() == "")
        begin_relabel(h)
        wait_until(lambda: panel.status.text() == message("naming_saving"))
    else:
        status = message("process_stalled", minutes=10) if quiet == "stalled" else message("process_stopping")
        forced.fields.update(run_left="", status=status, stalled=quiet == "stalled")
        wait_until(lambda: panel.status.text() == status)

    caption = panel.run_left
    assert caption.text() == ""
    assert caption.isVisible() is True
    assert panel.campaign_size.isVisible() is False
    assert caption.parentWidget() is panel.reclaim_button.parentWidget()
    middle = top_left(caption, panel).y() + caption.height() // 2
    button_top = top_left(panel.reclaim_button, panel).y()
    assert button_top <= middle < button_top + panel.reclaim_button.height()
    assert top_left(caption, panel).y() + caption.height() <= panel.status_area.y()
    assert button_geometry(panel) == estimating_geometry


@pytest.mark.parametrize("banner", [False, True], ids=["no-banner", "one-two-line-banner"])
def test_at_the_minimum_window_every_whole_run_text_fits_its_caption_and_the_height_is_unchanged(
        tmp_path, shown, request, banner):
    from PySide6.QtCore import QRect, Qt

    from app.theme import MIN_SIZES
    h = Harness(tmp_path)
    stop_runs_at_teardown(request, h)
    h.pick("S3")
    window = build_window(tmp_path, shown, h.vm, banner=banner)
    caption = window.process_panel.run_left

    h.run("S3")
    wait_until(lambda: caption.text() == message("process_run_estimating"))

    assert window.minimumSize().height() == MIN_SIZES["main"][1]
    texts = [message("process_run_estimating")] + [
        message("process_run_left", left=message(key, **fields)) for key, fields in TIME_LEFTS]
    row_height = window.process_panel.reclaim_button.height()
    for shown_text in texts:
        needed = caption.fontMetrics().boundingRect(
            QRect(0, 0, caption.width(), 1000), Qt.TextFlag.TextWordWrap, shown_text)
        assert needed.width() <= caption.width(), shown_text
        assert needed.height() <= min(2 * caption.fontMetrics().lineSpacing(), row_height), shown_text


@pytest.mark.parametrize("banner", [False, True], ids=["no-banner", "one-two-line-banner"])
def test_at_the_minimum_window_the_two_transcription_step_texts_fit_beside_their_widest_detail(
        tmp_path, shown, request, banner):
    h = Harness(tmp_path)
    stop_runs_at_teardown(request, h)
    h.pick("S3")
    window = build_window(tmp_path, shown, h.vm, banner=banner)
    panel = window.process_panel
    h.run("S3")

    for step_id, track in (("transcribe_mic", "mic"), ("transcribe_game", "game")):
        h.runner.feed(step(step_id), progress(track, 1.0, 4.0))
        wait_until(lambda: panel.step_line.text() == message(f"process_step_{step_id}")
                   and panel.step_detail.text() == message("process_step_percent", percent=25))
        step_text = message(f"process_step_{step_id}")
        assert panel.step_line.fontMetrics().horizontalAdvance(step_text) <= panel.step_line.width(), step_id
        for key, fields in TIME_LEFTS:
            widest = message("process_step_percent_left", percent=100, left=message(key, **fields))
            assert panel.step_detail.fontMetrics().horizontalAdvance(widest) <= panel.step_detail.width(), widest
