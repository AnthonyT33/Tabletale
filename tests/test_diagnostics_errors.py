"""Which failures the three view-models and the app hook report, and with what."""
import sys

import pytest
from diagnostics_fakes import SECRET, TRACE, Errors, assert_clean
from import_fakes import CANCELLED as IMPORT_CANCELLED
from import_fakes import ImportHarness, done
from pause_fakes import EMPTY, PausableSession
from process_vm_fakes import CANCELLED, DONE, Harness, begin_relabel

from core.devices import DeviceError
from core.recording import Poll

CRASH_CODE = 3221225477


def messaged(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def failed(kind, **extra):
    return {"type": "error", "kind": kind, "trace": list(TRACE), **extra}


def process_run(tmp_path, errors, mode):
    h = Harness(tmp_path, on_error=errors, resplit=mode == "resplit", naming=mode == "relabel")
    if mode == "process":
        h.run("S3")
    elif mode == "resplit":
        h.start_resplit("S1", 4)
    else:
        begin_relabel(h)
    return h


@pytest.mark.parametrize("mode, events, cancel, expected", [
    pytest.param("process", [failed("no_token")], False, [("process", "no_token", None, TRACE)], id="process-error"),
    pytest.param("resplit", [failed("diarization_model_unavailable")], False,
                 [("resplit", "diarization_model_unavailable", None, TRACE)], id="resplit-error"),
    pytest.param("relabel", [failed("voice_link_failed")], False,
                 [("relabel", "voice_link_failed", None, TRACE)], id="save-names-error"),
    pytest.param("process", [], False, [("process", "stopped", CRASH_CODE, [])], id="no-terminal-line"),
    pytest.param("process", [DONE], False, [], id="done"),
    pytest.param("process", [CANCELLED], True, [], id="cancelled"),
    pytest.param("process", [], True, [], id="no-terminal-line-after-cancel"),
])
def test_a_processing_run_reports_its_failure_once_with_its_area_and_nothing_when_done_or_cancelled(
        tmp_path, mode, events, cancel, expected):
    errors = Errors()
    h = process_run(tmp_path, errors, mode)
    if cancel:
        h.vm.cancel(h.now)
        h.tick()
    h.runner.code = CRASH_CODE

    h.finish(*events)
    h.tick()

    assert errors.calls == expected


@pytest.mark.parametrize("stop, expected", [
    pytest.param(True, [], id="stop-confirmed"),
    pytest.param(False, [("process", "stopped", CRASH_CODE, [])], id="stop-declined"),
])
def test_a_run_stopped_by_confirming_the_window_close_reports_nothing_if_the_window_stays_open(
        tmp_path, stop, expected):
    errors = Errors()
    h = process_run(tmp_path, errors, "process")
    assert h.vm.request_close() is False
    assert h.vm.answer_close(stop) is stop
    assert h.runner.kills == int(stop)
    h.runner.code = CRASH_CODE

    h.finish()
    h.tick()

    assert errors.calls == expected


def test_a_processing_child_that_cannot_be_launched_reports_start_failed_with_a_trace(tmp_path):
    errors = Errors()
    h = Harness(tmp_path, on_error=errors)
    h.start_error = OSError(SECRET)

    state = h.run("S3")

    assert state.status == messaged("process_start_failed")
    ((area, kind, code, trace),) = errors.calls
    assert (area, kind, code, trace[0]) == ("process", "start_failed", None, "OSError")
    assert_clean(trace)


def test_an_import_child_that_cannot_be_launched_reports_start_failed_with_a_trace(tmp_path):
    errors = Errors()
    h = ImportHarness(tmp_path, start_error=OSError(SECRET), on_error=errors)

    state = h.start_chosen()

    assert state.status == messaged("import_start_failed")
    ((area, kind, code, trace),) = errors.calls
    assert (area, kind, code, trace[0]) == ("import", "start_failed", None, "OSError")
    assert_clean(trace)


@pytest.mark.parametrize("events, cancel, expected", [
    pytest.param([failed("disk_full", file=None)], False, [("import", "disk_full", None, TRACE)], id="error"),
    pytest.param([], False, [("import", "stopped", CRASH_CODE, [])], id="no-terminal-line"),
    pytest.param([done("Night one")], False, [], id="done"),
    pytest.param([IMPORT_CANCELLED], True, [], id="cancelled"),
    pytest.param([], True, [], id="no-terminal-line-after-cancel"),
])
def test_an_import_run_reports_its_failure_once_and_nothing_when_done_or_cancelled(
        tmp_path, events, cancel, expected):
    errors = Errors()
    h = ImportHarness(tmp_path, on_error=errors)
    h.start_chosen()
    if cancel:
        h.vm.cancel(h.now)
        h.tick()
    h.runner.code = CRASH_CODE

    h.finish(*events)
    h.tick()

    assert errors.calls == expected


class FailingSession(PausableSession):
    def __init__(self, campaign_dir, start_error):
        super().__init__(campaign_dir)
        self.start_error = start_error
        self.stop_error = None
        self.stop_result = []

    def start(self, **kwargs):
        if self.start_error is not None:
            raise self.start_error
        super().start(**kwargs)

    def stop(self):
        super().stop()
        if self.stop_error is not None:
            raise self.stop_error
        return list(self.stop_result)


class RecordingRig:
    def __init__(self, tmp_path, start_error=None):
        from app.viewmodel import RecordingViewModel
        (tmp_path / "root" / "A").mkdir(parents=True)
        self.path = tmp_path / "root" / "A"
        self.errors = Errors()
        self.start_error = start_error
        self.session = None
        self.vm = RecordingViewModel(tmp_path / "root", tmp_path / "settings", self._make, on_error=self.errors)
        self.vm.select_campaign("A")
        self.vm.request_start(100.0)

    def _make(self, campaign_dir):
        self.session = FailingSession(campaign_dir, self.start_error)
        return self.session


@pytest.mark.parametrize("error, kind, type_line", [
    pytest.param(DeviceError("open_failed", SECRET, device=SECRET), "open_failed", "core.devices.DeviceError",
                 id="device-error"),
    pytest.param(OSError(SECRET), "folder_failed", "OSError", id="os-error"),
    pytest.param(RuntimeError(SECRET), "start_failed", "RuntimeError", id="unexpected-error"),
])
def test_a_recording_that_cannot_start_reports_one_error_with_its_kind_and_a_trace(
        tmp_path, error, kind, type_line):
    rig = RecordingRig(tmp_path, start_error=error)

    state = rig.vm.tick(100.0)

    assert state.banners == [messaged(kind, device=SECRET, path=rig.path)]
    ((area, reported, code, trace),) = rig.errors.calls
    assert (area, reported, code, trace[0]) == ("recording", kind, None, type_line)
    assert [line for line in trace if line.endswith(" in start")]
    assert_clean(rig.errors.calls)


def track_dies_on_a_tick(rig):
    rig.session.recording_poll = Poll({"mic": None, "table": None}, None, [], [("disk_full", "table")])
    rig.vm.tick(101.0)
    rig.session.recording_poll = EMPTY


def track_dies_at_pause(rig):
    rig.session.pause_result = [("writer", "mic")]
    rig.vm.request_pause(101.0)


def track_dies_at_stop(rig):
    rig.session.stop_result = [("disk_full", "mic")]
    rig.vm.request_stop(101.0)


@pytest.mark.parametrize("fail, kind", [
    pytest.param(track_dies_on_a_tick, "disk_full_table", id="from-a-tick"),
    pytest.param(track_dies_at_pause, "writer_mic", id="from-pause"),
    pytest.param(track_dies_at_stop, "disk_full_mic", id="from-stop"),
])
def test_a_lost_track_reports_one_error_naming_the_kind_and_the_track(tmp_path, fail, kind):
    rig = RecordingRig(tmp_path)

    fail(rig)
    rig.vm.tick(102.0)
    rig.vm.tick(103.0)

    assert rig.errors.calls == [("recording", kind, None, [])]


def stop_raises(rig):
    rig.session.stop_error = OSError(SECRET)
    rig.vm.request_stop(101.0)


def pause_raises(rig):
    rig.session.pause_error = OSError(SECRET)
    rig.vm.request_pause(101.0)


def unpause_raises(rig):
    rig.vm.request_pause(101.0)
    rig.session.unpause_error = RuntimeError(SECRET)
    rig.vm.request_unpause(102.0)


@pytest.mark.parametrize("fail, kind, type_line, method", [
    pytest.param(stop_raises, "not_finished", "OSError", "stop", id="stop"),
    pytest.param(pause_raises, "pause_not_saved", "OSError", "pause", id="pause"),
    pytest.param(unpause_raises, "unpause_failed", "RuntimeError", "unpause", id="continue"),
])
def test_a_stop_pause_or_continue_that_raises_reports_one_error_with_a_trace(
        tmp_path, fail, kind, type_line, method):
    rig = RecordingRig(tmp_path)

    fail(rig)
    state = rig.vm.tick(103.0)

    assert state.banners == [messaged(kind)]
    ((area, reported, code, trace),) = rig.errors.calls
    assert (area, reported, code, trace[0]) == ("recording", kind, None, type_line)
    assert [line for line in trace if line.endswith(f" in {method}")]
    assert_clean(trace)


def exc_info_of(fn):
    try:
        fn()
    except BaseException:
        return sys.exc_info()


def one_crash():
    raise ValueError(SECRET)


def another_crash():
    raise ValueError(SECRET)


@pytest.fixture
def hooked(monkeypatch):
    previous, errors = [], Errors()
    monkeypatch.setattr(sys, "excepthook", lambda *args: previous.append(args))
    from app.diagnostics import install_excepthook
    install_excepthook(errors)
    return previous, errors


def test_the_app_hook_reports_a_crash_once_per_trace_and_always_calls_the_previous_hook(hooked):
    previous, errors = hooked
    crashes = [exc_info_of(one_crash) for _ in range(3)]

    for info in crashes:
        sys.excepthook(*info)

    assert previous == crashes
    ((area, kind, code, trace),) = errors.calls
    assert (area, kind, code, trace[0]) == ("app", "crash", None, "ValueError")
    assert [line for line in trace if line.endswith(" in one_crash")]
    assert_clean(trace)

    sys.excepthook(*exc_info_of(another_crash))

    assert len(errors.calls) == 2
    assert [line for line in errors.calls[1][3] if line.endswith(" in another_crash")]


def test_the_app_hook_passes_a_keyboard_interrupt_on_without_reporting_it(hooked):
    previous, errors = hooked

    def interrupted():
        raise KeyboardInterrupt
    info = exc_info_of(interrupted)

    sys.excepthook(*info)

    assert previous == [info]
    assert errors.calls == []
