import time
from collections import Counter

import pytest
from home_fakes import HomeRig
from qt_fakes import qt_application
from update_fakes import FakeDialogVm, fake_state

pytest.importorskip("PySide6")

NO_UPDATE_VM = object()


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

    def make(fake=None, *, run_setup=None, folder="."):
        root = tmp_path / folder
        root.mkdir(exist_ok=True)
        rig = HomeRig(root)
        fake = fake if fake is not None else FakeDialogVm()
        window = RecordingWindow(rig.vm, run_setup, encyclopedia_vm=rig.encyclopedia_vm, home_vm=rig.home_vm,
                                 update_vm=None if fake is NO_UPDATE_VM else fake)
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


def message(key):
    from app.messages import MESSAGES
    return MESSAGES[key]


def no_setup(mode, step):
    pass


def setup_menu(window):
    from PySide6.QtWidgets import QMenuBar
    bars = window.findChildren(QMenuBar)
    assert len(bars) == 1
    return bars[0].actions()[0].menu()


def entry(window, key):
    found = [a for a in setup_menu(window).actions() if a.text() == message(key)]
    assert len(found) == 1, key
    return found[0]


class BoxCloser:
    """Polls for message boxes, records what each says, and closes it."""

    def __init__(self):
        from PySide6.QtCore import QTimer
        self.seen = []
        self.timer = QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMessageBox) and widget.isVisible():
                self.seen.append((widget.text(), widget.icon()))
                widget.accept()


def test_the_setup_menu_ends_with_the_two_update_entries_only_when_the_app_can_update_itself(build):
    for startup_on in (True, False):
        fake = FakeDialogVm()
        fake.startup_on = startup_on
        _, _, window = build(fake, run_setup=no_setup, folder=f"on_{startup_on}")

        separator, check, startup = setup_menu(window).actions()[-3:]

        assert separator.isSeparator()
        assert (check.text(), check.isCheckable()) == (message("update_menu_check"), False)
        assert (startup.text(), startup.isCheckable(), startup.isChecked()) == (
            message("update_menu_startup"), True, startup_on)

    unavailable = FakeDialogVm()
    unavailable.is_available = False
    for folder, fake in (("unavailable", unavailable), ("no_update_vm", NO_UPDATE_VM)):
        _, _, window = build(fake, run_setup=no_setup, folder=folder)
        actions = setup_menu(window).actions()
        texts = [a.text() for a in actions]
        assert message("update_menu_check") not in texts, folder
        assert message("update_menu_startup") not in texts, folder
        assert not actions[-1].isSeparator(), folder


@pytest.mark.parametrize("starts", [True, False], ids=["check_started", "check_refused"])
def test_choosing_check_for_updates_opens_the_dialog_only_when_a_check_starts(build, starts):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from app.update_dialog import UpdateDialog
    fake = FakeDialogVm()
    fake.check_result = starts
    _, _, window = build(fake, run_setup=no_setup)
    during = {}

    def tick_behind_the_dialog(dialog):
        before = len(fake.tick_idle)
        tick(window)
        tick(window)
        during["ticks"] = len(fake.tick_idle) - before
        during["dialogs"] = sum(isinstance(w, UpdateDialog) and w.isVisible() for w in QApplication.topLevelWidgets())

    closer = DialogCloser(tick_behind_the_dialog)
    entry(window, "update_menu_check").trigger()

    if starts:
        wait_until(lambda: closer.opened)
        assert during == {"ticks": 0, "dialogs": 1}
        before = len(fake.tick_idle)
        tick(window)
        assert len(fake.tick_idle) == before + 1
    else:
        QTest.qWait(200)
        closer.timer.stop()
        assert closer.opened == []
    assert fake.checks == [True]


def test_both_update_entries_are_disabled_while_recording(build):
    rig, _, window = build(run_setup=no_setup)
    entries = [entry(window, "update_menu_check"), entry(window, "update_menu_startup")]
    tick(window)
    assert [a.isEnabled() for a in entries] == [True, True]

    rig.vm.request_start(time.monotonic())
    tick(window)
    assert rig.vm.is_recording() is True
    assert [a.isEnabled() for a in entries] == [False, False]

    rig.vm.request_stop(time.monotonic())
    tick(window)
    assert [a.isEnabled() for a in entries] == [True, True]


@pytest.mark.parametrize("problem", [None, "Could not save it."], ids=["saved", "not_saved"])
def test_clicking_the_startup_entry_saves_the_new_value_once_and_a_refusal_warns_and_restores_the_tick(build, problem):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox
    fake = FakeDialogVm()
    fake.switch_problem = problem
    _, _, window = build(fake, run_setup=no_setup)
    startup = entry(window, "update_menu_startup")
    boxes = BoxCloser()

    startup.trigger()

    if problem is None:
        assert fake.switches == [False]
        assert not startup.isChecked()
        startup.trigger()
        assert fake.switches == [False, True]
        assert startup.isChecked()
        QTest.qWait(100)
        assert boxes.seen == []
    else:
        wait_until(lambda: boxes.seen)
        QTest.qWait(100)
        assert boxes.seen == [(problem, QMessageBox.Icon.Warning)]
        assert startup.isChecked()
        assert fake.switches == [False]
    boxes.timer.stop()


def test_a_dialog_opened_from_the_menu_that_ends_with_an_install_closes_the_window(build):
    rig, fake, window = build(run_setup=no_setup)
    closed = []
    original = rig.vm.request_close
    rig.vm.request_close = lambda now: closed.append(now) or original(now)

    def install(dialog):
        fake.current = fake_state("handover", progress=1.0, close_app=True)

    closer = DialogCloser(install)
    entry(window, "update_menu_check").trigger()
    wait_until(lambda: closer.opened)

    assert len(closed) == 1
    assert not window.isVisible()


def rendered_menu(window, qt_app):
    from PySide6.QtCore import QPoint
    menu = setup_menu(window)
    # away from the offscreen pointer, so no row is drawn highlighted
    menu.popup(QPoint(200, 200))
    qt_app.processEvents()
    image = menu.grab().toImage()
    menu.hide()
    return image


def row_pixels(window, image, action):
    """{(x, y): (r, g, b)} for one menu row, counted from the row's top-left corner."""
    rect = setup_menu(window).actionGeometry(action)
    ratio = image.devicePixelRatio()
    assert ratio == 1.0
    pixels = {}
    for x in range(rect.width()):
        for y in range(rect.height()):
            colour = image.pixelColor(rect.x() + x, rect.y() + y)
            pixels[x, y] = (colour.red(), colour.green(), colour.blue())
    return pixels


def near(rgb, token, tolerance=3):
    from app import theme
    value = theme.COLOURS[token].lstrip("#")
    return all(abs(channel - int(value[i:i + 2], 16)) <= tolerance for channel, i in zip(rgb, (0, 2, 4), strict=True))


def in_gutter(pixels, token):
    return [(x, y) for (x, y), rgb in pixels.items() if x < 40 and near(rgb, token)]


def text_start(pixels, from_x):
    """The first column at or after `from_x` holding something that is clearly not the row's background."""
    background = Counter(pixels.values()).most_common(1)[0][0]
    drawn = [x for (x, _), rgb in pixels.items()
             if x >= from_x and sum(abs(a - b) for a, b in zip(rgb, background, strict=True)) > 60]
    assert drawn
    return min(drawn)


@pytest.mark.parametrize("case", ["on", "off", "on_disabled", "text_edge"])
def test_the_setup_menu_draws_the_startup_switch_as_a_box_with_all_text_on_one_edge(build, qt_app, case):
    from app.setup_menu import MENU_ENTRIES
    fake = FakeDialogVm()
    fake.startup_on = case != "off"
    _, _, window = build(fake, run_setup=no_setup)
    startup = entry(window, "update_menu_startup")
    if case == "on_disabled":
        startup.setEnabled(False)

    image = rendered_menu(window, qt_app)
    pixels = row_pixels(window, image, startup)

    if case == "on":
        fill = in_gutter(pixels, "gold")
        assert fill
        xs, ys = [x for x, _ in fill], [y for _, y in fill]
        inside_box = [rgb for (x, y), rgb in pixels.items()
                      if min(xs) + 3 <= x <= max(xs) - 3 and min(ys) + 3 <= y <= max(ys) - 3]
        # only the tick is dark inside the gold fill; its thin antialiased line rarely hits on_gold exactly
        assert any(near(rgb, "on_gold", tolerance=40) for rgb in inside_box)
    elif case == "off":
        assert in_gutter(pixels, "edge")
        assert not in_gutter(pixels, "gold")
    elif case == "on_disabled":
        assert in_gutter(pixels, "divider_gold")
        assert not in_gutter(pixels, "gold")
    else:
        check_text = text_start(row_pixels(window, image, entry(window, "update_menu_check")), 2)
        startup_text = text_start(pixels, 34)
        assert 38 <= check_text <= 42 and 38 <= startup_text <= 42, (check_text, startup_text)
        assert abs(check_text - startup_text) <= 1, (check_text, startup_text)

        _, _, plain = build(NO_UPDATE_VM, run_setup=no_setup, folder="plain")
        first = next(a for a in setup_menu(plain).actions() if a.text() == MENU_ENTRIES[0][0])
        assert text_start(row_pixels(plain, rendered_menu(plain, qt_app), first), 2) < 17
