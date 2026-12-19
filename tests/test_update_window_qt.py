import time

import pytest
from home_fakes import HomeRig
from qt_fakes import qt_application
from update_fakes import FakeDialogVm, fake_state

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
def build(qt_app, tmp_path):
    from app.window import RecordingWindow
    windows = []

    def make(fake=None):
        rig = HomeRig(tmp_path)
        fake = fake if fake is not None else FakeDialogVm()
        window = RecordingWindow(rig.vm, encyclopedia_vm=rig.encyclopedia_vm, home_vm=rig.home_vm, update_vm=fake)
        windows.append(window)
        window.timer.stop()
        window.resize(1280, 720)
        window.show()
        qt_app.processEvents()
        return rig, fake, window

    yield make
    for window in windows:
        window.timer.stop()
        window.close()


def tick(window):
    window.timer.timeout.emit()


class DialogCloser:
    """Polls for the update dialog while the window's nested event loop runs, then lets `act` answer it and closes it."""

    def __init__(self, act=lambda dialog: None):
        from PySide6.QtCore import QTimer
        self.act = act
        self.opened = []
        self.timer = QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self):
        from PySide6.QtWidgets import QApplication

        from app.update_dialog import UpdateDialog
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, UpdateDialog) and widget.isVisible():
                self.opened.append(widget)
                self.timer.stop()
                self.act(widget)
                widget.accept()
                return


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the condition never held")


def test_the_window_passes_idle_true_only_when_nothing_is_recording_or_open(build, qt_app):
    from PySide6.QtWidgets import QDialog
    rig, fake, window = build()

    tick(window)
    assert fake.tick_idle[-1] is True

    rig.vm.request_start(time.monotonic())
    tick(window)
    assert rig.vm.is_recording() is True
    assert fake.tick_idle[-1] is False

    rig.vm.request_stop(time.monotonic())
    tick(window)
    assert fake.tick_idle[-1] is True

    modal = QDialog(window)
    modal.setModal(True)
    modal.show()
    qt_app.processEvents()
    tick(window)
    assert fake.tick_idle[-1] is False

    modal.close()
    qt_app.processEvents()
    tick(window)
    assert fake.tick_idle[-1] is True


def test_the_window_closes_through_the_normal_close_path_when_the_update_asks_the_app_to_close(build):
    rig, fake, window = build()
    closed = []
    original = rig.vm.request_close
    rig.vm.request_close = lambda now: closed.append(now) or original(now)
    fake.due = [fake_state("offer")]

    def answer_update(dialog):
        fake.current = fake_state("handover", progress=1.0, close_app=True)

    closer = DialogCloser(answer_update)
    tick(window)
    wait_until(lambda: closer.opened)

    assert len(closed) == 1
    assert not window.isVisible()


def test_the_window_stays_open_when_the_dialog_ends_without_asking_the_app_to_close(build):
    rig, fake, window = build()
    closed = []
    original = rig.vm.request_close
    rig.vm.request_close = lambda now: closed.append(now) or original(now)
    fake.due = [fake_state("offer")]

    closer = DialogCloser()
    tick(window)
    wait_until(lambda: closer.opened)

    assert closed == []
    assert window.isVisible()


def test_the_window_closes_on_a_tick_when_the_view_model_asks_the_app_to_close_with_no_dialog_open(build):
    rig, fake, window = build()
    closed = []
    original = rig.vm.request_close
    rig.vm.request_close = lambda now: closed.append(now) or original(now)
    fake.current = fake_state("handover", progress=1.0, close_app=True)

    tick(window)

    assert len(closed) == 1
    assert not window.isVisible()


def test_a_tick_leaves_the_window_open_while_the_view_model_does_not_ask_the_app_to_close(build):
    rig, fake, window = build()
    closed = []
    original = rig.vm.request_close
    rig.vm.request_close = lambda now: closed.append(now) or original(now)
    fake.current = fake_state("downloading", progress=0.5, close_app=False)

    tick(window)

    assert closed == []
    assert window.isVisible()
