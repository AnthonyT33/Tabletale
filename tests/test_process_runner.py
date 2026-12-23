import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from process_job_fakes import full_run_events, without_voices
from processing_fakes import BAD_FILE, Rig

REPO_ROOT = Path(__file__).resolve().parent.parent
FAKE_JOB = Path(__file__).resolve().parent / "fake_process_job.py"
CREATE_NO_WINDOW = 0x08000000
STAGE = {"type": "stage", "stage": "mic", "status": "started"}
PROGRESS = {"type": "progress", "stage": "game", "done": 3, "total": 4.5}
DONE = {"type": "done"}


class FakeStdout:
    def __init__(self):
        self.lines = queue.Queue()

    def feed(self, *lines):
        for line in lines:
            self.lines.put(line if isinstance(line, str) else json.dumps(line))

    def eof(self):
        self.lines.put(None)

    def readline(self):
        item = self.lines.get()
        if item is None:
            self.lines.put(None)
            return ""
        return item + "\n"

    def __iter__(self):
        return iter(self.readline, "")

    def close(self):
        pass


class FakeStdin:
    def __init__(self):
        self.ops = []
        self.error = None

    def write(self, text):
        if self.error is not None:
            raise self.error
        self.ops.append(("write", text))
        return len(text)

    def flush(self):
        if self.error is not None:
            raise self.error
        self.ops.append(("flush",))

    def close(self):
        self.ops.append(("close",))


class FakeStderr(io.TextIOWrapper):
    """A real pipe read end that stays open until `eof()`; `closes` counts the reader's close calls."""

    def __init__(self):
        read_fd, write_fd = os.pipe()
        super().__init__(io.BufferedReader(io.FileIO(read_fd, "rb")), encoding="utf-8", errors="replace")
        self.writer = os.fdopen(write_fd, "wb", buffering=0)
        self.closes = 0

    def feed(self, text):
        self.writer.write(text.encode("utf-8"))

    def eof(self):
        self.writer.close()

    def close(self):
        self.closes += 1
        super().close()


class FakeProc:
    def __init__(self):
        self.stdin, self.stdout, self.stderr = FakeStdin(), FakeStdout(), FakeStderr()
        self.returncode = None
        self.kills = 0
        self.kill_error = None
        self.exited = threading.Event()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self.exited.wait(timeout):
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.returncode

    def exit(self, code=0):
        self.returncode = code
        self.exited.set()

    def kill(self):
        self.kills += 1
        if self.kill_error is not None:
            raise self.kill_error


class FakePopen:
    def __init__(self, error=None):
        self.calls = []
        self.error = error
        self.proc = None

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error is not None:
            raise self.error
        self.proc = FakeProc()
        SPAWNED.append(self.proc)
        return self.proc


SPAWNED = []


@pytest.fixture(autouse=True)
def release_reader_threads():
    yield
    while SPAWNED:
        proc = SPAWNED.pop()
        proc.stdout.eof()
        proc.stderr.eof()
        proc.exit(0)


def runner_with(popen, **kwargs):
    from app.process_runner import ProcessRunner
    return ProcessRunner(popen=popen, **kwargs)


def pump(runner, until, timeout=30.0):
    """Polls until `until(events, finished)`; returns every event seen."""
    seen = []
    deadline = time.monotonic() + timeout
    while True:
        events, finished = runner.poll()
        seen += events
        if until(seen, finished):
            return seen
        if time.monotonic() > deadline:
            pytest.fail(f"the condition was not met in {timeout} s; saw {seen}")
        time.sleep(0.005)


def finish(runner, timeout=30.0):
    return pump(runner, lambda seen, finished: finished, timeout)


@pytest.mark.parametrize("platform, flags", [
    pytest.param("linux", {}, id="linux-adds-no-flag"),
    pytest.param("win32", {"creationflags": CREATE_NO_WINDOW}, id="windows-hides-the-console"),
])
def test_start_opens_one_child_with_the_session_and_settings_paths_and_the_piped_text_streams(
        tmp_path, monkeypatch, platform, flags):
    monkeypatch.setattr(sys, "platform", platform)
    popen = FakePopen()
    runner = runner_with(popen, prefix=("py", "-m", "app.process_job"))
    session, settings = tmp_path / "Camp" / "sessions" / "S3", tmp_path / "settings"

    runner.start(session, settings)

    assert len(popen.calls) == 1
    args, kwargs = popen.calls[0]
    assert list(args) == ["py", "-m", "app.process_job", str(session), str(settings)]
    assert Path(kwargs.pop("cwd")).resolve() == REPO_ROOT
    assert kwargs == {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE,
                      "stderr": subprocess.DEVNULL, "text": True, "encoding": "utf-8",
                      "errors": "replace", **flags}


@pytest.mark.parametrize("platform, flags", [
    pytest.param("linux", {}, id="linux-adds-no-flag"),
    pytest.param("win32", {"creationflags": CREATE_NO_WINDOW}, id="windows-hides-the-console"),
])
def test_start_with_relabel_appends_only_the_relabel_flag_and_a_plain_start_never_does(
        tmp_path, monkeypatch, platform, flags):
    monkeypatch.setattr(sys, "platform", platform)
    session, settings = tmp_path / "Camp" / "sessions" / "S1", tmp_path / "settings"
    plain, relabel = FakePopen(), FakePopen()

    runner_with(plain, prefix=("py", "-m", "app.process_job")).start(session, settings)
    runner_with(relabel, prefix=("py", "-m", "app.process_job")).start(session, settings, relabel=True)

    assert len(plain.calls) == 1 and len(relabel.calls) == 1
    assert list(plain.calls[0][0]) == ["py", "-m", "app.process_job", str(session), str(settings)]
    assert list(relabel.calls[0][0]) == ["py", "-m", "app.process_job", str(session), str(settings),
                                         "--relabel"]
    assert relabel.calls[0][1] == plain.calls[0][1]
    assert relabel.calls[0][1]["stdin"] == subprocess.PIPE
    for key, value in flags.items():
        assert relabel.calls[0][1][key] == value


def test_the_default_prefix_runs_the_child_module_with_the_current_python_and_an_oserror_propagates(
        tmp_path):
    popen = FakePopen()
    runner_with(popen).start(tmp_path / "S", tmp_path / "settings")
    assert list(popen.calls[0][0])[:3] == [sys.executable, "-m", "app.process_job"]
    with pytest.raises(OSError):
        runner_with(FakePopen(error=FileNotFoundError("no python"))).start(tmp_path, tmp_path)


def test_poll_returns_only_well_formed_events_in_order_and_drops_everything_else(tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(tmp_path, tmp_path)
    popen.proc.stdout.feed(
        STAGE, "garbage", "[1,2]",
        {"type": "stage", "stage": "bogus", "status": "started"},
        {"type": "progress", "stage": "mic", "done": "1", "total": 2},
        {"type": "progress", "stage": "mic", "done": 1, "total": True},
        {"type": "progress", "stage": "speakers", "done": 1, "total": 2},
        PROGRESS, {"type": "skipped", "file": 3}, DONE)
    popen.proc.stdout.eof()
    popen.proc.exit(0)
    assert finish(runner) == [STAGE, PROGRESS, DONE]


def test_the_run_is_finished_only_after_stdout_ends_and_the_process_has_exited(tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(tmp_path, tmp_path)
    popen.proc.stdout.feed(STAGE)
    popen.proc.exit(0)
    seen = pump(runner, lambda seen, finished: len(seen) == 1)
    for _ in range(5):
        events, finished = runner.poll()
        seen += events
        assert not finished
        time.sleep(0.01)
    popen.proc.stdout.feed(DONE)
    popen.proc.stdout.eof()
    assert seen + finish(runner) == [STAGE, DONE]

    other = FakePopen()
    second = runner_with(other)
    second.start(tmp_path, tmp_path)
    other.proc.stdout.feed(STAGE)
    other.proc.stdout.eof()
    seen = pump(second, lambda seen, finished: len(seen) == 1)
    for _ in range(5):
        events, finished = second.poll()
        assert not finished
        time.sleep(0.01)
    other.proc.exit(0)
    assert seen + finish(second) == [STAGE]


def test_cancel_writes_one_flushed_cancel_line_and_neither_cancel_nor_kill_ever_raises(tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(tmp_path, tmp_path)
    proc = popen.proc

    runner.cancel()
    assert proc.stdin.ops == [("write", "cancel\n"), ("flush",)]
    for error in (BrokenPipeError(), ValueError("write to closed file")):
        proc.stdin.error = error
        runner.cancel()

    runner.kill()
    assert proc.kills == 1
    proc.kill_error = ProcessLookupError()
    runner.kill()
    assert proc.kills == 2


@pytest.fixture
def child(tmp_path):
    from app.process_runner import ProcessRunner
    rig = Rig(tmp_path / "Data" / "Camp")
    runner = ProcessRunner(prefix=[sys.executable, str(FAKE_JOB)])
    yield runner, rig.session_dir, tmp_path / "settings"
    runner.kill()


def first_mic_progress(seen, finished):
    return any(e["type"] == "progress" and e["stage"] == "mic" for e in seen)


def test_a_real_child_reports_the_full_run_and_its_engine_noise_never_reaches_the_events(child):
    runner, session, settings = child
    runner.start(session, settings)
    events = finish(runner)
    assert without_voices(events) == full_run_events(BAD_FILE)
    assert "noise" not in json.dumps(events)


def test_cancelling_a_real_child_ends_it_with_a_cancelled_event_within_ten_seconds(child, monkeypatch):
    monkeypatch.setenv("FAKE_JOB_SLOW", "1")
    runner, session, settings = child
    runner.start(session, settings)
    seen = pump(runner, first_mic_progress)
    runner.cancel()
    events = seen + pump(runner, lambda seen, finished: finished, timeout=10)
    assert events[-1] == {"type": "cancelled"}
    assert {"type": "done"} not in events


def test_killing_a_real_child_ends_the_run_with_no_terminal_event(child, monkeypatch):
    monkeypatch.setenv("FAKE_JOB_SLOW", "1")
    runner, session, settings = child
    runner.start(session, settings)
    seen = pump(runner, first_mic_progress)
    runner.kill()
    events = seen + finish(runner, timeout=10)
    assert {e["type"] for e in events} <= {"estimate", "stage", "progress", "skipped", "step"}
