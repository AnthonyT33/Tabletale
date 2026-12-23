import sys
import threading
import time

import pytest
from auto_process_fakes import add_chunked
from diagnostics_fakes import SECRET, assert_clean, facts
from home_fakes import HomeRig
from process_vm_fakes import FakeRunner
from qt_fakes import qt_application
from wizard_fakes import SERVICE_USER, TOK, FakeStore, Held, Immediate

pytest.importorskip("PySide6")


def messaged(key):
    from app.messages import MESSAGES
    return MESSAGES[key]


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


@pytest.fixture
def shown(qt_app):
    windows = []

    def show(window):
        from PySide6.QtTest import QTest
        windows.append(window)
        window.resize(1280, 720)
        window.show()
        window.activateWindow()
        assert QTest.qWaitForWindowActive(window)
        return window

    yield show
    for window in windows:
        window.timer.stop()
        if window.process_panel is not None:
            window.process_panel.timer.stop()
        window.hide()
        window.deleteLater()


def tick(window):
    window.timer.timeout.emit()
    if window.process_panel is not None:
        window.process_panel.timer.timeout.emit()


def build_window(tmp_path, worker, *, select="Camp", diagnostics_vm=None):
    from app.diagnostics import LastErrorStore
    from app.diagnostics_vm import DiagnosticsViewModel
    from app.handoff_dialog import copy_to_clipboard
    from app.process_vm import ProcessViewModel
    from app.window import RecordingWindow
    rig = HomeRig(tmp_path, select=select, others=("Other",))
    add_chunked(rig.campaign, "Old", 100)
    settings = rig.root / "settings"
    process_vm = ProcessViewModel(settings, FakeRunner, rig.vm.campaign_dir, rig.vm.is_recording)
    if diagnostics_vm is None:
        diagnostics_vm = DiagnosticsViewModel(LastErrorStore(settings), copy_to_clipboard, collect=facts,
                                              submit=worker.submit)
    window = RecordingWindow(rig.vm, process_vm=process_vm, encyclopedia_vm=rig.encyclopedia_vm,
                             home_vm=rig.home_vm, diagnostics_vm=diagnostics_vm)
    return rig, process_vm, window


def copy_button(window):
    from PySide6.QtWidgets import QPushButton
    (button,) = [b for b in window.findChildren(QPushButton) if b.text() == messaged("diagnostics_button")]
    return button


def idle(rig, process_vm):
    pass


def recording(rig, process_vm):
    rig.vm.request_start(100.0)
    assert rig.vm.is_recording()


def processing(rig, process_vm):
    process_vm.tick(1.0)
    process_vm.select_session(0)
    process_vm.start()
    assert process_vm.running()


@pytest.mark.parametrize("select, arrange", [
    pytest.param(None, idle, id="no-campaign"),
    pytest.param("Camp", recording, id="while-recording"),
    pytest.param("Camp", processing, id="while-processing"),
])
def test_the_home_button_copies_the_report_in_every_situation(tmp_path, shown, select, arrange):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    rig, process_vm, window = build_window(tmp_path, Immediate(), select=select)
    shown(window)
    arrange(rig, process_vm)
    tick(window)
    assert rig.vm.campaign_dir() == (None if select is None else rig.campaign)
    window.tabs.setCurrentIndex(0)
    QGuiApplication.clipboard().setText("untouched")
    button = copy_button(window)
    assert button.isVisibleTo(window)
    assert window.home.isVisibleTo(window)
    assert (button.toolTip(), button.accessibleDescription()) == (messaged("diagnostics_tip"),) * 2

    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    tick(window)

    assert QGuiApplication.clipboard().text().splitlines()[0] == "Tabletale diagnostics"


def test_focus_stays_off_the_campaign_picker_while_collecting_and_returns_to_the_button(tmp_path, shown):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QComboBox
    worker = Held()
    _, _, window = build_window(tmp_path, worker)
    shown(window)
    tick(window)
    button = copy_button(window)
    button.setFocus()
    assert window.focusWidget() is button

    QTest.keyClick(button, Qt.Key.Key_Space)
    tick(window)

    assert not button.isEnabled()
    assert not isinstance(window.focusWidget(), QComboBox)

    worker.run()
    tick(window)

    assert button.isEnabled()
    assert window.focusWidget() is button


def copied_report(vm):
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.clipboard().setText("untouched")
    vm.copy()
    deadline = time.monotonic() + 20
    while vm.tick().status != messaged("diagnostics_copied"):
        assert time.monotonic() < deadline, vm.tick().status
        time.sleep(0.02)
    return QGuiApplication.clipboard().text().splitlines()


def refuse_to_start(*args, **kwargs):
    raise OSError(SECRET)


def test_the_entry_points_wiring_puts_every_view_models_error_and_a_crash_into_the_copied_report(
        tmp_path, qt_app, monkeypatch):
    import app.__main__ as entry
    from app.import_vm import ImportViewModel
    from app.paths import project_root
    from app.process_vm import ProcessViewModel
    from app.viewmodel import RecordingViewModel
    from core.update_check import current_version
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    settings = tmp_path / "settings"
    campaign = tmp_path / "data" / "Camp"
    add_chunked(campaign, "Old", 100)

    on_error, diagnostics_vm = entry._diagnostics_wiring(settings)

    recorder = RecordingViewModel(tmp_path / "data", settings, refuse_to_start, on_error=on_error)
    recorder.select_campaign("Camp")
    recorder.request_start(100.0)
    lines = copied_report(diagnostics_vm)
    assert "Last error: recording, folder_failed" in lines
    assert f"App version then: {current_version(project_root())}" in lines

    runner = FakeRunner(start_error=OSError(SECRET))
    process_vm = ProcessViewModel(settings, lambda: runner, lambda: campaign, lambda: False, on_error=on_error)
    process_vm.tick(1.0)
    process_vm.select_session(0)
    process_vm.start()
    assert "Last error: process, start_failed" in copied_report(diagnostics_vm)

    from import_fakes import ImportRunner
    import_vm = ImportViewModel(campaign, lambda: ImportRunner(OSError(SECRET)), lambda folder: None,
                                mtime=lambda path: 100.0, on_error=on_error)
    import_vm.choose_files([str(tmp_path / "a.wav")])
    import_vm.tick(1.0)
    import_vm.start()
    import_vm.tick(2.0)
    assert "Last error: import, start_failed" in copied_report(diagnostics_vm)

    try:
        raise ValueError(SECRET)
    except ValueError:
        sys.excepthook(*sys.exc_info())
    assert "Last error: app, crash" in copied_report(diagnostics_vm)


def raise_secret(*args, **kwargs):
    raise RuntimeError(SECRET)


def wait_in_dialog(condition):
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, "the wizard never got there"
        QTest.qWait(20)


def press(dialog, label):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton

    def ready():
        return [b for b in dialog.findChildren(QPushButton)
                if b.text() == label and b.isEnabled() and b.isVisibleTo(dialog)]

    wait_in_dialog(ready)
    QTest.mouseClick(ready()[0], Qt.MouseButton.LeftButton)
    QTest.qWait(150)


def use_next_wizard(act):
    """Run `act(dialog)` inside the next wizard's modal loop, then close it; returns what `act` raised."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from app.wizard_window import WizardDialog
    failures = []

    def poke():
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, WizardDialog):
            QTimer.singleShot(20, poke)
            return
        try:
            act(dialog)
        except BaseException as exc:
            failures.append(exc)
        finally:
            dialog.close()

    QTimer.singleShot(0, poke)
    return failures


def wizard_launcher(tmp_path, monkeypatch, default_root):
    import app.__main__ as entry
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    settings = tmp_path / "settings"
    on_error, diagnostics_vm = entry._diagnostics_wiring(settings)
    launch = entry._wizard_wiring(default_root, settings, FakeStore({SERVICE_USER: TOK}), on_error)
    return launch, diagnostics_vm, settings


def assert_reported_and_kept(diagnostics_vm, settings, kind):
    from app.diagnostics import LastErrorStore
    lines = copied_report(diagnostics_vm)
    assert f"Last error: wizard, {kind}" in lines
    assert_clean("\n".join(lines))
    kept = LastErrorStore(settings).last()
    assert kept is not None
    assert (kept["area"], kept["kind"]) == ("wizard", kind)
    assert_clean((settings / "last-error.json").read_text(encoding="utf-8"))


def test_a_failure_in_the_first_run_wizard_reaches_the_copied_report_and_survives_a_restart(
        tmp_path, qt_app, monkeypatch):
    blocker = tmp_path / "Anna"
    blocker.write_text("x", encoding="utf-8")
    launch, diagnostics_vm, settings = wizard_launcher(tmp_path, monkeypatch, blocker / "Data")

    def next_twice(dialog):
        press(dialog, "Next")
        press(dialog, "Next")

    failures = use_next_wizard(next_twice)
    launch()

    assert failures == []
    assert_reported_and_kept(diagnostics_vm, settings, "data_folder_failed")


def test_a_failure_in_a_single_step_wizard_run_reaches_the_copied_report_and_survives_a_restart(
        tmp_path, qt_app, monkeypatch):
    from app.wizard_state import LINKS
    monkeypatch.setattr("webbrowser.open", raise_secret)
    launch, diagnostics_vm, settings = wizard_launcher(tmp_path, monkeypatch, tmp_path / "data")

    failures = use_next_wizard(lambda dialog: press(dialog, LINKS["hf_account"][0][0]))
    launch("one", "hf_account")

    assert failures == []
    assert_reported_and_kept(diagnostics_vm, settings, "link_failed")


def test_closing_the_wizard_on_a_failed_install_leaves_it_for_the_home_button(
        tmp_path, shown, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    monkeypatch.setattr("core.install.UvInstaller.run", raise_secret)
    launch, diagnostics_vm, _ = wizard_launcher(tmp_path, monkeypatch, tmp_path / "data")

    def fail_the_install(dialog):
        press(dialog, "Install")
        wait_in_dialog(lambda: dialog.notice.text() == messaged("install_failed"))

    failures = use_next_wizard(fail_the_install)
    assert launch("one", "install") is None
    assert failures == []

    _, _, window = build_window(tmp_path, Immediate(), select=None, diagnostics_vm=diagnostics_vm)
    shown(window)
    tick(window)
    window.tabs.setCurrentIndex(0)
    QGuiApplication.clipboard().setText("untouched")
    QTest.mouseClick(copy_button(window), Qt.MouseButton.LeftButton)
    deadline = time.monotonic() + 30
    while QGuiApplication.clipboard().text() == "untouched":
        assert time.monotonic() < deadline, "nothing was copied"
        tick(window)
        QTest.qWait(20)

    lines = QGuiApplication.clipboard().text().splitlines()
    assert "Last error: wizard, install_failed" in lines
    assert_clean("\n".join(lines))


def install_that_fails(monkeypatch, block):
    def run(self):
        block()
        raise RuntimeError(SECRET)
    monkeypatch.setattr("core.install.UvInstaller.run", run)


def token_check_that(refused):
    def patch(monkeypatch, block):
        def whoami(self, token):
            from core.hf_token import HubError
            block()
            if refused:
                raise HubError("unauthorized")
            return {}
        monkeypatch.setattr("core.hf_token.HubClient.whoami", whoami)
        monkeypatch.setattr("core.hf_token.HubClient.fetch_config", lambda self, repo, token: "config.yaml")
    return patch


def press_install(dialog):
    press(dialog, "Install")


def press_check(dialog):
    dialog.token.setText(TOK)
    press(dialog, "Check")


@pytest.mark.parametrize("step, patch, start", [
    pytest.param("install", install_that_fails, press_install, id="install-then-fails"),
    pytest.param("verify_download", token_check_that(refused=True), press_check, id="token-check-then-fails"),
    pytest.param("verify_download", token_check_that(refused=False), press_check, id="token-check-then-passes"),
])
def test_a_job_that_ends_after_the_wizard_is_closed_records_and_raises_nothing(
        tmp_path, qt_app, monkeypatch, step, patch, start):
    from PySide6.QtTest import QTest

    from app.diagnostics import LastErrorStore
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def block():
        started.set()
        release.wait(30)
        finished.set()

    patch(monkeypatch, block)
    launch, _, settings = wizard_launcher(tmp_path, monkeypatch, tmp_path / "data")
    escaped, hooked = [], sys.excepthook

    def collect(kind, value, traceback):
        escaped.append(repr(value))
        hooked(kind, value, traceback)

    monkeypatch.setattr(sys, "excepthook", collect)

    def start_and_leave(dialog):
        start(dialog)
        wait_in_dialog(started.is_set)

    failures = use_next_wizard(start_and_leave)
    try:
        launch("one", step)
        assert failures == []
        assert started.is_set() and not finished.is_set(), "the wizard was not closed mid-job"
    finally:
        release.set()
    assert finished.wait(30)
    QTest.qWait(500)

    assert escaped == []
    assert LastErrorStore(settings).last() is None
