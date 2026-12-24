"""Build notes in the main window: the button, the running Process tab, closing mid-run and the reload after."""
from datetime import datetime

import pytest
from ai_pass_helpers import block, entity
from build_notes_fakes import NotesHarness, done_line, make_ai_root, write_party
from home_fakes import HomeRig
from memory_fakes import paste
from qt_fakes import qt_application
from session_tree import build_sl1
from test_process_runner import release_reader_threads  # noqa: F401

pytest.importorskip("PySide6")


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
    for _ in range(150):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the window never reached the expected state")


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


class DialogHarness(NotesHarness):
    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        write_party(self.campaign, {"Jordan": "Dungeon Master", "Anthony": "Ra"})
        self.ai_root, self.ai_files = make_ai_root(tmp_path, "small_gpu")
        self.app_dir.mkdir()
        (self.app_dir / "config.toml").write_text('[session]\nmy_name = "Anthony"\n', encoding="utf-8")

    def make_notes(self, session_dir, on_start):
        from app.notes_vm import NotesViewModel
        return NotesViewModel(session_dir, on_start, app_dir=self.app_dir, ai_root=self.ai_root,
                              catalogue=self.ai_files.catalogue)


def focus_order(start, wanted):
    order, widget = [], start
    for _ in range(300):
        widget = widget.nextInFocusChain()
        if widget in wanted:
            order.append(widget)
        if widget is start:
            break
    return order


def test_pressing_build_notes_and_start_shows_the_running_tab_and_closing_then_asks_about_notes(
        tmp_path, shown, monkeypatch):
    from PySide6.QtCore import QPoint, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

    from app.process_panel import ProcessPanel
    h = DialogHarness(tmp_path)
    panel = shown(ProcessPanel(h.vm))
    (button,) = [b for b in panel.findChildren(QPushButton) if b.text() == message("build_notes_button")]
    h.pick("S3")
    wait_until(lambda: not button.isEnabled())
    h.vm.select_session(4)
    wait_until(button.isEnabled)

    def left(widget):
        return widget.mapTo(panel, QPoint(0, 0)).x()

    assert left(button) < left(panel.reclaim_button)
    assert button.mapTo(panel, QPoint(0, 0)).y() == panel.reclaim_button.mapTo(panel, QPoint(0, 0)).y()
    wanted = (button, panel.reclaim_button, panel.share_button)
    assert focus_order(panel.cancel, wanted) == list(wanted)

    titles, tries = [], []

    def press_start():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            tries.append(1)
            if len(tries) < 200:
                QTimer.singleShot(20, press_start)
            return
        titles.append(dialog.windowTitle())
        try:
            (go,) = [b for b in dialog.findChildren(QPushButton) if b.text() == message("build_notes_start")]
            go.click()
        finally:
            if dialog.isVisible():
                titles.append("still open")
                dialog.reject()

    QTimer.singleShot(0, press_start)
    button.click()

    assert titles == [message("build_notes_title", session="S1")]
    wait_until(lambda: panel.cancel.isEnabled())
    assert panel.status.text() == message("build_notes_running", session="S1")
    assert panel.activity.isVisible() is True
    assert button.isEnabled() is False

    asked = []

    def answer_no(box):
        asked.append(box.text())
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "exec", answer_no)
    assert panel.confirm_close() is False
    assert asked == [message("build_notes_close_confirm")]
    assert h.popen.proc.kills == 0

    h.end(done_line())
    wait_until(lambda: button.isEnabled())


def end_run_at_teardown(request, h):
    """A window closed while a run is going asks a modal question and would hang the test."""
    def stop():
        proc = h.popen.proc
        if proc is not None and proc.returncode is None:
            h.end()

    request.addfinalizer(stop)


def list_texts(part):
    from PySide6.QtWidgets import QListWidget
    return "\n".join(lst.item(i).text() for lst in part.findChildren(QListWidget) for i in range(lst.count()))


@pytest.mark.parametrize("ending", ["done", "cancelled", "failed"])
@pytest.mark.parametrize("tab, added", [("campaign", "Zebulon Quince"), ("home", "The zebra crossed the river.")])
def test_the_tab_on_show_reloads_after_a_finished_notes_run_and_not_after_a_cancelled_or_failed_one(
        tmp_path, shown, request, tab, added, ending):
    from PySide6.QtTest import QTest

    from app.window import RecordingWindow
    from core.memory_ingest import ingest_paste
    rig = HomeRig(tmp_path / "home")
    (tmp_path / "process").mkdir()
    h = NotesHarness(tmp_path / "process", tree=False)
    h.dir = h.campaign = build_sl1(rig.campaign)
    window = RecordingWindow(rig.vm, process_vm=h.vm, encyclopedia_vm=rig.encyclopedia_vm, home_vm=rig.home_vm)
    window.resize(1280, 720)
    shown(window)
    end_run_at_teardown(request, h)
    title = message("shell_campaign_tab" if tab == "campaign" else "shell_home_tab")
    (index,) = [i for i in range(window.tabs.count()) if window.tabs.tabText(i) == title]
    window.tabs.setCurrentIndex(index)
    part = window.tabs.currentWidget()
    h.start_notes("S1")
    ingest_paste(rig.campaign, h.session_path("S1"), paste(block(
        "The zebra crossed the river.", entities=[entity("Zebulon Quince", summary="A ferryman.")])),
        {"Dee": "Narrator"}, datetime(2026, 12, 23, 10, 0))
    QTest.qWait(300)
    assert added not in list_texts(part)

    h.end({"done": done_line(), "cancelled": {"type": "cancelled"},
           "failed": {"type": "error", "kind": "failed"}}[ending])

    if ending == "done":
        wait_until(lambda: added in list_texts(part))
    else:
        QTest.qWait(500)
        assert added not in list_texts(part)
    assert window.tabs.currentWidget() is part
