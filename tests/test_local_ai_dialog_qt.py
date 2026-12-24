"""The Local AI dialog's faces and keys, and its entry in the recording window's Setup menu."""
import time

import pytest
from home_fakes import HomeRig
from local_ai_fakes import CUDART, ENGINE, GB, GPU_NAME, LARGE, MODEL, SPARE, UNPACKED, LocalAiRig, fetch
from qt_fakes import qt_application
from update_fakes import FakeDialogVm, fake_state

pytest.importorskip("PySide6")

NO_VM = object()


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
def open_dialog(qt_app):
    from PySide6.QtTest import QTest
    made = []

    def make(rig):
        from app.local_ai_dialog import LocalAiDialog
        dialog = LocalAiDialog(rig.vm, None)
        made.append(dialog)
        dialog.show()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        qt_app.processEvents()
        return dialog

    yield make
    for dialog in made:
        dialog.hide()
        dialog.deleteLater()


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def size(n):
    from app.storage_sizes import format_size
    return format_size(n)


def spy(vm, name):
    """Count calls to `vm.<name>` and still make them."""
    calls, real = [], getattr(vm, name)

    def counted(*args):
        calls.append(args)
        return real(*args)

    setattr(vm, name, counted)
    return calls


def face(tmp_path, kind, **facts):
    """A rig whose view-model is showing the `kind` face; a 6 GB card unless `facts` say otherwise."""
    if kind == "unsupported":
        facts = dict(gpu=None, cores=2, ram=4096)
    rig = LocalAiRig(tmp_path, **facts)
    if kind == "ready":
        fetch(rig.root, "small_gpu", rig.files)
    assert rig.vm.open(True) is True
    if kind != "checking":
        rig.run()
    if kind in ("working", "failed"):
        rig.vm.download()
    if kind == "failed":
        from core.update_check import UpdateError
        rig.client.error = UpdateError("offline")
        rig.run()
    assert rig.vm.state().kind == kind
    return rig


def visible_buttons(dialog):
    from PySide6.QtWidgets import QPushButton
    return [b for b in dialog.findChildren(QPushButton) if b.isVisible()]


def button_texts(dialog):
    return sorted(b.text() for b in visible_buttons(dialog))


def button(dialog, key):
    found = [b for b in visible_buttons(dialog) if b.text() == message(key)]
    assert len(found) == 1, (key, button_texts(dialog))
    return found[0]


def labels(dialog):
    from PySide6.QtWidgets import QLabel
    return sorted(w.text() for w in dialog.findChildren(QLabel) if w.isVisible() and w.text())


def press(dialog, key):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(dialog.focusWidget() or dialog, getattr(Qt.Key, "Key_" + key))


def click(widget):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def wait_until(condition):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if condition():
            return
        QTest.qWait(20)
    raise AssertionError("the condition never held")


def sizes_text(rig, name):
    total = rig.files.size(ENGINE, CUDART, name)
    return message("local_ai_sizes", download=size(total), needed=size(total + UNPACKED["cuda"] + SPARE),
                   free=size(3 * GB))


def about_text(model_class):
    return message("local_ai_about", model=message(f"ai_model_{model_class}"))


def expected_face(rig, kind):
    """(label texts besides the title, button keys) for each face."""
    total = rig.files.size(ENGINE, CUDART, MODEL)
    ready = [message("local_ai_ready", models=message("ai_model_small")), message("local_ai_build_notes")]
    texts, keys = {
        "checking": ([message("local_ai_checking")], ("local_ai_cancel",)),
        "unsupported": ([message("ai_plan_too_weak")], ("local_ai_close",)),
        "offer": ([message("ai_plan_small_gpu", gpu=GPU_NAME), sizes_text(rig, MODEL), about_text("small"),
                   message("local_ai_build_notes")], ("local_ai_download", "local_ai_close")),
        "working": ([message("local_ai_progress", received=size(0), total=size(total)),
                     message("local_ai_keep_open")], ("local_ai_cancel",)),
        "failed": ([message("local_ai_offline")], ("local_ai_try_again", "local_ai_close")),
        "ready": (ready, ("local_ai_close",)),
        "ready-with-other": (ready, ("local_ai_other", "local_ai_close")),
    }[kind]
    if kind == "working":
        texts = [*texts, message("local_ai_downloading", model=message("ai_model_small"))]
    if kind in ("offer", "working"):
        texts = [*texts, message("ai_models_tested")]
    return texts, keys


@pytest.mark.parametrize("kind", ["checking", "unsupported", "offer", "working", "failed", "ready",
                                  "ready-with-other"])
def test_each_face_shows_only_its_own_text_and_buttons(tmp_path, open_dialog, kind):
    from PySide6.QtWidgets import QProgressBar
    rig = face(tmp_path, "ready", gpu="8gb") if kind == "ready-with-other" else face(tmp_path, kind)

    dialog = open_dialog(rig)

    texts, keys = expected_face(rig, kind)
    assert labels(dialog) == sorted([message("local_ai_title"), *texts])
    assert button_texts(dialog) == sorted(message(key) for key in keys)
    bars = [bar for bar in dialog.findChildren(QProgressBar) if bar.isVisible()]
    assert len(bars) == (1 if kind in ("checking", "working") else 0)
    assert dialog.isModal()
    if kind == "ready-with-other":
        others = spy(rig.vm, "other_model")
        click(button(dialog, "local_ai_other"))
        assert len(others) == 1
        wait_until(lambda: message("local_ai_download") in button_texts(dialog))


def test_enter_on_the_offer_closes_and_only_a_deliberate_press_downloads(tmp_path, open_dialog, qt_app):
    rig = face(tmp_path, "checking", gpu="8gb")
    downloads = spy(rig.vm, "download")
    dialog = open_dialog(rig)
    rig.submit.complete()
    wait_until(lambda: message("local_ai_download") in button_texts(dialog))
    qt_app.processEvents()
    assert dialog.focusWidget() is button(dialog, "local_ai_close")
    assert not button(dialog, "local_ai_download").isDefault()

    press(dialog, "Return")

    assert downloads == []
    assert not dialog.isVisible()

    rig = face(tmp_path / "enter", "offer")
    downloads = spy(rig.vm, "download")
    dialog = open_dialog(rig)
    button(dialog, "local_ai_download").setFocus()
    press(dialog, "Return")
    assert len(downloads) == 1

    rig = face(tmp_path / "click", "offer")
    downloads = spy(rig.vm, "download")
    click(button(open_dialog(rig), "local_ai_download"))
    assert len(downloads) == 1


def radios(dialog):
    """The visible radio buttons, top to bottom."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QRadioButton
    shown = [r for r in dialog.findChildren(QRadioButton) if r.isVisible()]
    return sorted(shown, key=lambda r: r.mapTo(dialog, QPoint(0, 0)).y())


@pytest.mark.parametrize("card", ["8gb", "6gb"])
def test_a_choice_of_two_models_is_a_pair_of_radios_that_enter_leaves_alone(tmp_path, open_dialog, card):
    rig = face(tmp_path, "offer", gpu=card)
    chosen, downloads = spy(rig.vm, "choose"), spy(rig.vm, "download")
    cancels, dismissals = spy(rig.vm, "cancel"), spy(rig.vm, "dismiss")
    dialog = open_dialog(rig)
    if card == "6gb":
        assert radios(dialog) == []
        return
    large, small = radios(dialog)
    assert [large.text(), small.text()] == [message("ai_opt_large_gpu"), message("ai_opt_small_gpu")]
    assert (large.isChecked(), small.isChecked()) == (True, False)
    assert sizes_text(rig, LARGE) in labels(dialog)

    click(small)

    wait_until(lambda: sizes_text(rig, MODEL) in labels(dialog))
    assert about_text("small") in labels(dialog)
    assert (large.isChecked(), small.isChecked()) == (False, True)
    assert chosen == [("small_gpu",)]
    for radio in (small, large):
        for key in ("Return", "Enter"):
            radio.setFocus()
            assert dialog.focusWidget() is radio
            press(dialog, key)

            assert (downloads, cancels, dismissals, len(chosen)) == ([], [], [], 1), (radio.text(), key)
            assert dialog.isVisible()


@pytest.mark.parametrize("kind", ["checking", "unsupported", "offer", "working", "failed", "ready"])
def test_escape_and_the_close_box_cancel_work_in_progress_and_dismiss_the_rest(tmp_path, open_dialog, kind):
    for number, leave in enumerate((lambda d: press(d, "Escape"), lambda d: d.close())):
        rig = face(tmp_path / str(number), kind)
        cancels, dismissals = spy(rig.vm, "cancel"), spy(rig.vm, "dismiss")
        dialog = open_dialog(rig)

        leave(dialog)

        busy = kind in ("checking", "working")
        assert (len(cancels), len(dismissals)) == ((1, 0) if busy else (0, 1))
        assert not dialog.isVisible()
        assert rig.vm.state() is None


def test_the_dialog_follows_a_download_through_a_failure_and_a_retry_to_ready(tmp_path, open_dialog):
    from core.update_check import UpdateError
    rig = face(tmp_path, "working")
    dialog = open_dialog(rig)

    rig.client.error = UpdateError("offline")
    rig.submit.complete()
    wait_until(lambda: message("local_ai_try_again") in button_texts(dialog))
    assert message("local_ai_offline") in labels(dialog)

    rig.client.error = None
    click(button(dialog, "local_ai_try_again"))
    wait_until(lambda: button_texts(dialog) == [message("local_ai_cancel")])
    rig.submit.complete()

    ready = message("local_ai_ready", models=message("ai_model_small"))
    wait_until(lambda: ready in labels(dialog))
    assert button_texts(dialog) == [message("local_ai_close")]
    assert dialog.isVisible()


@pytest.fixture
def build(qt_app, tmp_path):
    from app.window import RecordingWindow
    windows = []

    def make(rig=None, *, platform="win32", update=None, folder="."):
        root = tmp_path / folder
        root.mkdir(exist_ok=True)
        home = HomeRig(root)
        if rig is None:
            rig = LocalAiRig(root, platform=platform)
        window = RecordingWindow(home.vm, lambda mode, step: None, encyclopedia_vm=home.encyclopedia_vm,
                                 home_vm=home.home_vm, update_vm=update,
                                 local_ai_vm=None if rig is NO_VM else rig.vm)
        windows.append(window)
        window.timer.stop()
        window.resize(1280, 720)
        window.show()
        qt_app.processEvents()
        return home, rig, window

    yield make
    for window in windows:
        window.timer.stop()
        window.close()


def setup_actions(window):
    from PySide6.QtWidgets import QMenuBar
    (bar,) = window.findChildren(QMenuBar)
    return bar.actions()[0].menu().actions()


def local_ai_entry(window):
    (entry,) = [a for a in setup_actions(window) if a.text() == message("local_ai_menu")]
    return entry


@pytest.mark.parametrize("case", ["with-updates", "without-updates", "absent"])
def test_the_local_ai_entry_sits_between_the_setup_steps_and_the_update_entries(build, case):
    from app.setup_menu import MENU_ENTRIES
    if case == "absent":
        for folder, kwargs in (("linux", dict(platform="linux")), ("none", dict(rig=NO_VM))):
            _, _, window = build(folder=folder, **kwargs)
            actions = setup_actions(window)
            assert message("local_ai_menu") not in [a.text() for a in actions], folder
            assert actions[-1].text() == MENU_ENTRIES[-1][0], folder
        return
    _, _, window = build(update=FakeDialogVm() if case == "with-updates" else None)

    actions = setup_actions(window)
    at = actions.index(local_ai_entry(window))

    assert actions[at - 1].isSeparator()
    assert actions[at - 2].text() == MENU_ENTRIES[-1][0]
    if case == "with-updates":
        assert actions[at + 1].isSeparator()
        assert actions[at + 2].text() == message("update_menu_check")
    else:
        assert at == len(actions) - 1


class DialogVisitor:
    """Polls for the Local AI dialog while the window's nested loop runs, then lets `act` look at it and closes it."""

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

        from app.local_ai_dialog import LocalAiDialog
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, LocalAiDialog) and widget.isVisible():
                self.opened.append(widget)
                self.timer.stop()
                try:
                    self.act(widget)
                finally:
                    widget.reject()
                return


class IdleUpdateVm(FakeDialogVm):
    """Hands out its due item only to an idle window, as the real view-model does."""

    def tick(self, idle):
        self.tick_idle.append(idle)
        return self.due.pop(0) if idle and self.due else None


@pytest.mark.parametrize("starts", [True, False], ids=["check_started", "check_refused"])
def test_choosing_the_entry_opens_the_dialog_only_when_a_check_starts_and_leaves_the_window_usable(
        build, qt_app, starts):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from app.update_dialog import UpdateDialog
    update = IdleUpdateVm()
    home, rig, window = build(update=update)
    if starts:
        opens = spy(rig.vm, "open")
    else:
        opens = []
        rig.vm.open = lambda idle: opens.append((idle,)) or False
    update_dialogs = []

    def while_open(dialog):
        update.due = [fake_state("offer")]
        window.timer.timeout.emit()
        window.timer.timeout.emit()
        update_dialogs.extend(w for w in QApplication.topLevelWidgets()
                              if isinstance(w, UpdateDialog) and w.isVisible())

    visitor = DialogVisitor(while_open)
    local_ai_entry(window).trigger()

    if starts:
        wait_until(lambda: visitor.opened)
        assert update_dialogs == []
        assert len(update.due) == 1
        update.due = []
    else:
        QTest.qWait(200)
        visitor.timer.stop()
        assert visitor.opened == []
    assert opens == [(True,)]
    assert window.isVisible()
    home.vm.request_start(time.monotonic())
    window.timer.timeout.emit()
    assert home.vm.is_recording()


def test_the_entry_is_disabled_while_recording_and_enabled_again_after_stop(build):
    home, _, window = build()
    entry = local_ai_entry(window)
    window.timer.timeout.emit()
    assert entry.isEnabled()

    home.vm.request_start(time.monotonic())
    window.timer.timeout.emit()
    assert home.vm.is_recording()
    assert not entry.isEnabled()

    home.vm.request_stop(time.monotonic())
    window.timer.timeout.emit()
    assert entry.isEnabled()
