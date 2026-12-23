import json

import pytest
from process_vm_fakes import ORDER, FakeRunner, Harness
from processing_fakes import dump
from qt_fakes import qt_application
from test_process_vm_players import campaign_file, last_run, message, number_file
from test_resplit_dialog_qt import BoxPresser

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
    from PySide6.QtTest import QTest
    widgets = []

    def show(widget):
        widgets.append(widget)
        widget.show()
        widget.activateWindow()
        assert QTest.qWaitForWindowActive(widget)
        qt_app.processEvents()
        return widget

    yield show
    for widget in widgets:
        timer = getattr(widget, "timer", None)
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


def build(tmp_path, shown, name="S3", prepare=None, **kwargs):
    from app.process_panel import ProcessPanel
    h = Harness(tmp_path, players=True, **kwargs)
    campaign_file(h, 4)
    if prepare is not None:
        prepare(h)
    h.tick()
    h.vm.select_session(ORDER.index(name))
    return h, shown(ProcessPanel(h.vm))


def players_box(panel):
    from PySide6.QtWidgets import QLineEdit
    found = [e for e in panel.findChildren(QLineEdit) if e.accessibleName() == message("session_players_label")]
    assert len(found) == 1
    return found[0]


def shown_labels(panel, key):
    from PySide6.QtWidgets import QLabel
    return [w for w in panel.findChildren(QLabel) if w.text() == message(key) and w.isVisible()]


def type_over(box, text):
    from PySide6.QtTest import QTest
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, text)


def stored(h, name="S3"):
    path = number_file(h, name)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def delete_recording_of_s2(h):
    path = h.session_path("S2") / "manifest.json"
    dump(path, {**json.loads(path.read_text(encoding="utf-8")), "raw_audio": "deleted"})


def test_the_box_shows_the_view_models_text_state_tooltip_name_and_not_set_placeholder(tmp_path, shown):
    h, panel = build(tmp_path, shown, prepare=delete_recording_of_s2)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4")
    assert box.isEnabled() is True
    assert box.toolTip() == message("session_players_hint")
    assert shown_labels(panel, "session_players_label")
    assert shown_labels(panel, "session_players_note")

    h.recording = True
    wait_until(lambda: not box.isEnabled())
    h.recording = False
    wait_until(lambda: box.isEnabled())

    campaign_file(h, 0)
    wait_until(lambda: box.text() == "")
    assert box.placeholderText() == message("session_players_not_set")

    h.vm.select_session(ORDER.index("S2"))
    wait_until(lambda: not box.isEnabled())
    assert box.toolTip() == message("session_players_audio_removed")


@pytest.mark.parametrize("how", ["enter", "focus-away"])
def test_typed_text_survives_ticks_and_is_saved_on_enter_or_when_focus_leaves(tmp_path, shown, how):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    h, panel = build(tmp_path, shown)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4")

    type_over(box, "1")
    QTest.qWait(600)
    QTest.keyClicks(box, "2")
    QTest.qWait(600)
    assert box.text() == "12"
    assert stored(h) is None

    if how == "enter":
        QTest.keyClick(box, Qt.Key.Key_Return)
    else:
        panel.sessions.setFocus()

    wait_until(lambda: stored(h) == {"players": 12})

    h.vm.select_session(ORDER.index("S2"))
    wait_until(lambda: box.text() == "4")

def test_pressing_process_takes_the_typed_number_before_the_child_starts(tmp_path, shown):
    h, panel = build(tmp_path, shown)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4" and panel.process.isEnabled())
    seen = []
    h.start_hook = lambda: seen.append(stored(h))

    type_over(box, "5")
    panel.process.click()

    wait_until(lambda: len(seen) == 1)
    assert seen == [{"players": 5}]


def test_pressing_process_with_refused_text_starts_nothing_and_hands_the_box_back_selected(tmp_path, shown):
    from PySide6.QtTest import QTest
    h, panel = build(tmp_path, shown)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4" and panel.process.isEnabled())

    type_over(box, "abc")
    panel.sessions.setFocus()
    QTest.qWait(400)
    assert box.hasFocus() is False
    panel.process.setFocus()
    panel.process.click()
    QTest.qWait(400)

    assert [start for runner in h.runners for start in runner.starts] == []
    assert shown_labels(panel, "session_players_bad")
    assert box.text() == "abc"
    assert box.hasFocus() is True
    assert box.selectedText() == "abc"


def capture_resplit_dialogs(monkeypatch, on_open):
    from app.resplit_dialog import ResplitDialog
    for name in ("exec", "open", "show"):
        monkeypatch.setattr(ResplitDialog, name, lambda dialog, *args: on_open(dialog) or 0)


def done_session(h):
    last_run(h, "S1", 4)


def test_process_again_with_a_changed_number_opens_resplit_prefilled_and_starts_only_when_confirmed(
        tmp_path, shown, monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton
    opened = []
    choice = []

    def on_open(dialog):
        opened.append(dialog.findChild(QLineEdit).text())
        if choice[-1] == "cancel":
            dialog.reject()
            return
        presser = BoxPresser("yes")
        next(b for b in dialog.findChildren(QPushButton) if b.text() == message("resplit_start")).click()
        wait_until(lambda: presser.seen)
        presser.timer.stop()

    capture_resplit_dialogs(monkeypatch, on_open)
    h, panel = build(tmp_path, shown, name="S1", prepare=done_session, resplit=True, real_resplit=True)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4" and panel.process.isEnabled())

    choice.append("cancel")
    type_over(box, "5")
    panel.process.click()
    wait_until(lambda: opened == ["5"])
    QTest.qWait(200)
    assert [start for runner in h.runners for start in runner.starts] == []

    choice.append("confirm")
    wait_until(lambda: panel.process.isEnabled())
    panel.process.click()
    wait_until(lambda: any(runner.starts for runner in h.runners))
    assert opened == ["5", "5"]
    assert [r for runner in h.runners for r in runner.resplits] == [5]


def test_process_again_with_an_unchanged_number_starts_a_plain_run_and_opens_no_dialog(
        tmp_path, shown, monkeypatch):
    opened = []
    capture_resplit_dialogs(monkeypatch, opened.append)
    h, panel = build(tmp_path, shown, name="S1", prepare=done_session, resplit=True, real_resplit=True)
    box = players_box(panel)
    wait_until(lambda: box.text() == "4" and panel.process.isEnabled())

    panel.process.click()

    wait_until(lambda: any(runner.starts for runner in h.runners))
    assert [r for runner in h.runners for r in runner.resplits] == [None]
    assert opened == []


def test_the_entry_points_players_factory_builds_a_box_that_shows_the_campaigns_number(tmp_path):
    import app.__main__ as entry
    from app.process_vm import ProcessViewModel
    h = Harness(tmp_path)
    campaign_file(h, 4)
    vm = ProcessViewModel(h.settings_dir, FakeRunner, lambda: h.campaign, lambda: False,
                          players=entry._make_players())
    vm.tick(1.0)
    vm.select_session(ORDER.index("S3"))

    assert vm.tick(2.0).players == "4"
