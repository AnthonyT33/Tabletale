import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_process_runner import (CREATE_NO_WINDOW, DONE, REPO_ROOT, FakePopen, finish,  # noqa: F401
                                 release_reader_threads, runner_with)

HEADER = re.compile(r"^== app\.process_job started \d{4}-\d\d-\d\d \d\d:\d\d:\d\d ==$")
BODY = "Zq8Lm2Xv5Rt9Bn4Wc7Hj1Kd6Fy3Gs0Pa8UeQr5"
TOKEN = BODY[:34]
EXISTING_KWARGS = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "text": True, "encoding": "utf-8",
                   "errors": "replace"}


def patch_open_log(monkeypatch, replacement):
    """Replaces `open_log` where the runner looks it up, whether it imported the name or the module."""
    import app.child_log
    import app.process_runner
    monkeypatch.setattr(app.child_log, "open_log", replacement)
    if hasattr(app.process_runner, "open_log"):
        monkeypatch.setattr(app.process_runner, "open_log", replacement)


def session_folder(tmp_path):
    session = tmp_path / "Camp" / "sessions" / "S3"
    session.mkdir(parents=True)
    return session


def log_lines(path):
    return path.read_bytes().decode("utf-8").split("\n")[:-1]


@pytest.mark.parametrize("platform, flags", [
    pytest.param("linux", {}, id="linux-adds-no-flag"),
    pytest.param("win32", {"creationflags": CREATE_NO_WINDOW}, id="windows-hides-the-console"),
])
def test_a_run_in_an_existing_session_pipes_stderr_and_opens_the_log_in_a_new_work_folder(
        tmp_path, monkeypatch, platform, flags):
    from app.child_log import processing_log_path
    session = session_folder(tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    popen = FakePopen()
    runner = runner_with(popen)

    runner.start(session, tmp_path / "settings")

    assert (session / "work").is_dir()
    assert runner.log_path == processing_log_path(session)
    kwargs = dict(popen.calls[0][1])
    assert Path(kwargs.pop("cwd")).resolve() == REPO_ROOT
    assert kwargs == {**EXISTING_KWARGS, "stderr": subprocess.PIPE, **flags}
    assert HEADER.match(log_lines(runner.log_path)[0])


def test_a_missing_session_folder_gets_no_log_no_new_folders_and_stderr_is_discarded(tmp_path):
    session = tmp_path / "Camp" / "sessions" / "S3"
    popen = FakePopen()
    runner = runner_with(popen)

    runner.start(session, tmp_path / "settings")

    assert len(popen.calls) == 1
    assert popen.calls[0][1]["stderr"] == subprocess.DEVNULL
    assert runner.log_path is None
    assert not (tmp_path / "Camp").exists()


def test_start_args_without_a_log_path_discards_stderr_and_has_no_log(tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)

    runner.start_args(["a", "b"])

    assert popen.calls[0][1]["stderr"] == subprocess.DEVNULL
    assert runner.log_path is None
    assert list(popen.calls[0][0])[-2:] == ["a", "b"]


def test_a_log_that_cannot_be_opened_still_starts_the_child_with_stderr_discarded(tmp_path):
    from app.child_log import processing_log_path
    session = session_folder(tmp_path)
    processing_log_path(session).mkdir(parents=True)
    popen = FakePopen()
    runner = runner_with(popen)

    runner.start(session, tmp_path / "settings")

    assert len(popen.calls) == 1
    assert popen.calls[0][1]["stderr"] == subprocess.DEVNULL
    assert runner.log_path is None


def test_a_child_that_cannot_be_started_leaves_the_log_closed_and_the_error_reaches_the_caller(
        tmp_path, monkeypatch):
    closed = []

    class RecordingLog:
        def write_line(self, text):
            pass

        def close(self):
            closed.append(True)

    patch_open_log(monkeypatch, lambda *args, **kwargs: RecordingLog())
    runner = runner_with(FakePopen(error=OSError("no python")))

    with pytest.raises(OSError):
        runner.start(session_folder(tmp_path), tmp_path / "settings")

    assert closed == [True]


CHATTY = f"""
import sys
err = sys.stderr.buffer
err.write(b"a\\rb\\n")
err.write(b"tok hf_{TOKEN}\\n")
for number in range({{count}}):
    err.write(b"line %07d padding padding padding\\n" % number)
err.flush()
err.write(b"LAST\\n")
err.flush()
print('{{"type":"done"}}', flush=True)
"""

SPOOF = """
import sys
sys.stderr.write('{"type":"done"}\\n')
sys.stderr.flush()
sys.exit(1)
"""


RUN_FILE = "import runpy, sys; runpy.run_path(sys.argv[1])"


@pytest.fixture
def started(tmp_path):
    from app.process_runner import ProcessRunner
    runners = []

    def start(script, log_path):
        script_file = tmp_path / "child.py"
        script_file.write_text(script, encoding="utf-8")
        runner = ProcessRunner(prefix=(sys.executable, "-c", RUN_FILE))
        runner.start_args([str(script_file)], log_path=log_path)
        runners.append(runner)
        return runner
    yield start
    for runner in runners:
        runner.kill()


def test_a_real_child_that_floods_stderr_still_finishes_and_leaves_a_masked_capped_log_ending_in_its_last_line(
        tmp_path, started):
    from app.child_log import LOG_MAX_BYTES
    path = tmp_path / "x.txt"
    script = CHATTY.replace("{count}", str(2 * LOG_MAX_BYTES // 30))
    runner = started(script, path)

    events = finish(runner)

    assert events[-1] == DONE
    assert runner.exit_code() == 0
    deadline = time.monotonic() + 30
    while True:
        lines = log_lines(path) if path.exists() else []
        if lines and lines[-1] == "LAST":
            break
        assert time.monotonic() < deadline, "the log never ended with LAST"
        time.sleep(0.05)
    assert path.stat().st_size <= LOG_MAX_BYTES
    assert lines[1:3] == ["a", "b"]
    assert "tok hf_***" in lines
    assert TOKEN not in path.read_bytes().decode("utf-8")
    assert BODY[10:20] not in path.read_bytes().decode("utf-8")


def test_a_line_on_stderr_that_looks_like_a_protocol_event_is_logged_but_never_an_event(tmp_path, started):
    path = tmp_path / "x.txt"
    runner = started(SPOOF, path)

    events = finish(runner)

    assert events == []
    assert runner.exit_code() == 1
    deadline = time.monotonic() + 30
    while '{"type":"done"}' not in (log_lines(path) if path.exists() else []):
        assert time.monotonic() < deadline, "the spoofed line never reached the log"
        time.sleep(0.05)


def test_poll_never_closes_stderr_only_the_drain_does_once_the_pipe_has_ended(tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(session_folder(tmp_path), tmp_path / "settings")
    proc = popen.proc
    proc.stdout.eof()
    proc.exit(0)

    def poll_a_few_times():
        finish(runner)
        for _ in range(5):
            runner.poll()
            time.sleep(0.01)
    poller = threading.Thread(target=poll_a_few_times, daemon=True)
    poller.start()
    poller.join(10)
    assert not poller.is_alive(), "poll() hung, as closing a pipe a thread is reading does"
    assert proc.stderr.closes == 0

    proc.stderr.eof()
    deadline = time.monotonic() + 2
    while proc.stderr.closes == 0:
        assert time.monotonic() < deadline, "the drain never closed stderr"
        time.sleep(0.005)
    runner.poll()
    assert proc.stderr.closes == 1


def test_the_exit_code_is_unknown_until_poll_has_reported_the_run_finished_even_if_the_child_already_exited(
        tmp_path):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(session_folder(tmp_path), tmp_path / "settings")
    assert runner.exit_code() is None
    popen.proc.stdout.eof()
    popen.proc.exit(3)
    assert runner.exit_code() is None

    finish(runner)

    assert runner.exit_code() == 3


@pytest.mark.parametrize("code", [0, 3, 3221225477])
def test_the_exit_code_after_the_run_is_the_code_the_operating_system_reported(tmp_path, code):
    popen = FakePopen()
    runner = runner_with(popen)
    runner.start(session_folder(tmp_path), tmp_path / "settings")
    popen.proc.stdout.eof()
    popen.proc.exit(code)

    finish(runner)

    assert runner.exit_code() == code
