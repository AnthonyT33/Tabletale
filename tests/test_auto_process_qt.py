import json

import pytest
from auto_process_fakes import ON, add_chunked, text
from process_vm_fakes import DONE, FakeRunner
from qt_fakes import qt_application

from core.recording import Poll

pytest.importorskip("PySide6")


class WritingSession:
    """A recording session that writes `sessions/N` as the real one does: unfinished until it is stopped."""

    def __init__(self, campaign_dir):
        self.campaign_dir = campaign_dir
        self.devices = {"mic": "Mic", "table": "Speakers"}
        self.state = "new"
        self.session_dir = None

    def start(self):
        self.session_dir = add_chunked(self.campaign_dir, "N", ended=False)
        self.state = "recording"

    def stop(self):
        add_chunked(self.campaign_dir, "N", ended=True)
        self.state = "stopped"
        return []

    def poll(self, now):
        return Poll({"mic": None, "table": None}, {"mic": "pass", "table": "pass"}, [], [])

    def elapsed(self, now):
        return 1.0


class WindowRig:
    def __init__(self, tmp_path, *, settings=None, wired=False):
        from app.process_vm import ProcessViewModel
        from app.viewmodel import RecordingViewModel
        root = tmp_path / "data"
        self.campaign = root / "Camp"
        add_chunked(self.campaign, "Old", 100)
        self.settings_dir = tmp_path / "settings"
        if settings is not None:
            self.settings_dir.mkdir(parents=True)
            (self.settings_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        self.sessions = []
        self.runners = []
        wiring = {}
        if wired:
            from app.__main__ import _recording_wiring
            wiring = _recording_wiring(lambda: self.process_vm)
        self.vm = RecordingViewModel(root, self.settings_dir, self._make_session, **wiring)
        self.process_vm = ProcessViewModel(self.settings_dir, self._make_runner, self.vm.campaign_dir,
                                           self.vm.is_recording)

    def _make_session(self, campaign_dir):
        self.sessions.append(WritingSession(campaign_dir))
        return self.sessions[-1]

    def _make_runner(self):
        self.runners.append(FakeRunner())
        return self.runners[-1]

    def window(self, *, all_tabs=False):
        from app.encyclopedia_vm import EncyclopediaViewModel
        from app.home_vm import HomeViewModel
        from app.window import RecordingWindow
        extra = {"encyclopedia_vm": EncyclopediaViewModel(), "home_vm": HomeViewModel()} if all_tabs else {}
        return RecordingWindow(self.vm, process_vm=self.process_vm, **extra)

    def saved(self):
        from core.settings import load_settings
        return load_settings(self.settings_dir)["auto_process"]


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
        from PySide6.QtTest import QTest
        windows.append(window)
        stop_timers(window)
        window.resize(1280, 720)
        window.show()
        window.activateWindow()
        assert QTest.qWaitForWindowActive(window)
        return window

    yield show
    for window in windows:
        stop_timers(window)
        window.hide()
        window.deleteLater()


def timers(window):
    found = (getattr(owner, "timer", None) for owner in (window, window.process_panel))
    return [timer for timer in found if timer is not None]


def stop_timers(window):
    for timer in timers(window):
        timer.stop()


def tick(window):
    for timer in timers(window):
        timer.timeout.emit()


def auto_box(window):
    from PySide6.QtWidgets import QCheckBox

    from app.messages import MESSAGES
    boxes = [b for b in window.findChildren(QCheckBox) if b.text() == MESSAGES["auto_process_label"]]
    assert len(boxes) == 1
    return boxes[0]


def select_tab(window, key):
    from app.messages import MESSAGES
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    window.tabs.setCurrentIndex(titles.index(MESSAGES[key]))


def spy_on_saves(rig, monkeypatch):
    calls = []
    real = rig.process_vm.set_auto_process

    def set_auto_process(on):
        calls.append(on)
        real(on)

    monkeypatch.setattr(rig.process_vm, "set_auto_process", set_auto_process)
    return calls


def test_the_one_box_starts_unchecked_saves_on_a_click_and_stays_usable_while_recording_and_running(
        tmp_path, shown):
    from app.messages import MESSAGES
    rig = WindowRig(tmp_path)
    window = shown(rig.window())
    box = auto_box(window)
    assert box.isVisible() is True
    assert box.isChecked() is False
    assert box.toolTip() == MESSAGES["auto_process_tip"]
    assert box.accessibleDescription() == MESSAGES["auto_process_tip"]

    box.click()
    tick(window)
    assert box.isChecked() is True
    assert rig.saved() is True

    window.start.click()
    tick(window)
    assert rig.vm.is_recording() is True
    assert box.isEnabled() is True
    window.start.click()
    tick(window)

    window.process_panel.process.click()
    tick(window)
    assert rig.process_vm.running() is True
    assert box.isEnabled() is True


def test_a_stored_on_setting_shows_ticked_and_only_the_users_click_saves(tmp_path, shown, monkeypatch):
    rig = WindowRig(tmp_path, settings=ON)
    calls = spy_on_saves(rig, monkeypatch)
    window = shown(rig.window())
    box = auto_box(window)

    for _ in range(3):
        tick(window)
    assert box.isChecked() is True
    box.setChecked(False)
    tick(window)

    assert calls == []
    assert box.isChecked() is True
    assert rig.saved() is True


def test_tab_from_the_tab_bar_reaches_the_box_and_space_switches_it(tmp_path, shown, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    rig = WindowRig(tmp_path)
    window = shown(rig.window(all_tabs=True))
    select_tab(window, "shell_process_tab")
    tick(window)
    box = auto_box(window)
    bar = window.tabs.tabBar()
    bar.setFocus()
    assert qt_app.focusWidget() is bar

    QTest.keyClick(bar, Qt.Key.Key_Tab)
    assert qt_app.focusWidget() is box
    QTest.keyClick(box, Qt.Key.Key_Space)
    tick(window)

    assert rig.saved() is True
    assert box.isChecked() is True


def test_start_then_stop_processes_the_recording_without_focus_landing_on_cancel(tmp_path, shown, qt_app):
    from PySide6.QtWidgets import QLabel, QPushButton
    rig = WindowRig(tmp_path, settings=ON, wired=True)
    window = shown(rig.window())
    window.start.setFocus()
    window.start.click()
    tick(window)

    window.start.setFocus()
    window.start.click()
    tick(window)
    tick(window)

    folder = rig.campaign / "sessions" / "N"
    assert len(rig.runners) == 1
    assert rig.runners[0].starts == [(folder, rig.settings_dir, False)]
    running = text("auto_process_running", folder)
    assert [label.text() for label in window.findChildren(QLabel)
            if label.text() == running and label.isVisible()] == [running]
    assert window.start.isEnabled() is False
    cancel = [b for b in window.findChildren(QPushButton) if b.text() == "Cancel" and b.isVisible()]
    assert len(cancel) == 1 and cancel[0].isEnabled()
    assert qt_app.focusWidget() is not cancel[0]

    rig.runners[0].feed(DONE, finished=True)
    tick(window)
    tick(window)
    assert window.start.isEnabled() is True


def test_closing_while_recording_and_answering_yes_starts_no_run(tmp_path, shown, qt_app):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    rig = WindowRig(tmp_path, settings=ON, wired=True)
    window = shown(rig.window())
    window.start.click()
    tick(window)
    answered = []

    def answer_yes():
        for box in qt_app.topLevelWidgets():
            if isinstance(box, QMessageBox) and box.isVisible():
                answered.append(box.text())
                yes = box.button(QMessageBox.StandardButton.Yes)
                box.reject() if yes is None else yes.click()

    poller = QTimer()
    poller.timeout.connect(answer_yes)
    poller.start(20)
    try:
        window.close()
        tick(window)
        tick(window)
    finally:
        poller.stop()

    assert len(answered) == 1
    assert window.isVisible() is False
    assert rig.vm.is_recording() is False
    assert rig.runners == []


def test_the_box_shows_on_the_process_tab_only_from_the_first_paint_and_after_a_tick(tmp_path, shown):
    rig = WindowRig(tmp_path)
    window = shown(rig.window(all_tabs=True))
    box = auto_box(window)
    assert box.isVisible() is False

    for key, visible in (("shell_home_tab", False), ("shell_process_tab", True), ("shell_campaign_tab", False)):
        select_tab(window, key)
        assert box.isVisible() is visible, key
        tick(window)
        assert box.isVisible() is visible, key
