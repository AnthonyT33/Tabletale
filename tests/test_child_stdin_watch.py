import io
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from process_job_fakes import StdinPipe

REPO_ROOT = Path(__file__).resolve().parent.parent
WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="the poll path is Windows-only")
NOT_WINDOWS = pytest.mark.skipif(sys.platform == "win32", reason="Windows polls pipes")


@pytest.fixture
def watched():
    """`start()` runs `watch_stdin` over a real pipe; returns (pipe, cancels), one list entry per `on_cancel`."""
    pipes, threads = [], []

    def start():
        from app.child_stdin import watch_stdin
        pipe, cancels = StdinPipe(), []
        thread = watch_stdin(pipe.stdin, lambda: cancels.append(time.monotonic()))
        pipes.append(pipe)
        threads.append(thread)
        return pipe, cancels
    yield start
    for pipe in pipes:
        pipe.close_write()
    for thread in threads:
        thread.join(timeout=2)
    for pipe in pipes:
        pipe.stdin.close()


def wait_for(condition, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def test_watch_stdin_returns_a_daemon_thread():
    from app.child_stdin import watch_stdin
    pipe = StdinPipe()
    thread = watch_stdin(pipe.stdin, lambda: None)
    try:
        assert isinstance(thread, threading.Thread)
        assert thread.daemon is True
    finally:
        pipe.close_write()
        thread.join(timeout=2)
        pipe.stdin.close()


def test_an_unknown_line_does_not_cancel_and_a_cancel_line_cancels_exactly_once(watched):
    pipe, cancels = watched()
    pipe.write("hello\n")
    time.sleep(0.5)
    assert cancels == []

    pipe.write("cancel\n")

    assert wait_for(lambda: len(cancels) == 1, 2)
    time.sleep(0.5)
    assert len(cancels) == 1


def test_closing_the_write_end_cancels_exactly_once(watched):
    pipe, cancels = watched()
    time.sleep(0.3)
    assert cancels == []

    pipe.close_write()

    assert wait_for(lambda: len(cancels) == 1, 2)
    time.sleep(0.5)
    assert len(cancels) == 1


def run_child(code, *, timeout=10):
    """Runs `code` in a child whose stdin pipe the parent keeps open; returns (exit code, stdout) or fails on timeout."""
    child = subprocess.Popen([sys.executable, "-c", code], cwd=REPO_ROOT, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        child.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        pytest.fail(f"the child did not exit within {timeout} s")
    finally:
        out, err = child.stdout.read(), child.stderr.read()
        child.stdout.close()
        child.stderr.close()
        child.stdin.close()
    return child.returncode, out, err


def test_a_child_exits_while_its_stdin_watcher_is_still_waiting():
    code, out, err = run_child(
        "import sys\n"
        "from app.child_stdin import watch_stdin\n"
        "watch_stdin(sys.stdin, lambda: None)\n"
        "print('ready', flush=True)\n")
    assert code == 0, err
    assert out.strip() == "ready"


@WINDOWS_ONLY
def test_the_main_thread_can_load_scipy_blas_while_the_watcher_runs_on_windows():
    pytest.importorskip("scipy.linalg.blas")
    code, out, err = run_child(
        "import sys, time\n"
        "from app.child_stdin import watch_stdin\n"
        "watch_stdin(sys.stdin, lambda: None)\n"
        "time.sleep(0.6)\n"
        "import scipy.linalg.blas\n"
        "print('ok', flush=True)\n")
    assert code == 0, err
    assert out.strip() == "ok"


def test_a_stdin_without_a_file_descriptor_is_not_polled():
    from app.child_stdin import pipe_poller
    assert pipe_poller(io.StringIO("x")) is None


@NOT_WINDOWS
def test_a_real_pipe_is_not_polled_off_windows():
    from app.child_stdin import pipe_poller
    pipe = StdinPipe()
    try:
        assert pipe_poller(pipe.stdin) is None
    finally:
        pipe.close_write()
        pipe.stdin.close()


@WINDOWS_ONLY
def test_a_real_pipe_is_polled_on_windows_and_peek_reports_the_bytes_waiting():
    from app.child_stdin import pipe_poller
    pipe = StdinPipe()
    try:
        poller = pipe_poller(pipe.stdin)
        assert poller is not None
        peek, read = poller
        assert peek() == 0

        pipe.write("cancel\n")

        assert peek() == 7
        assert read(7) == b"cancel\n"
        assert peek() == 0
    finally:
        pipe.close_write()
        pipe.stdin.close()


@WINDOWS_ONLY
def test_a_disk_file_is_not_polled_on_windows(tmp_path):
    from app.child_stdin import pipe_poller
    path = tmp_path / "input.txt"
    path.write_text("cancel\n", encoding="utf-8")
    with open(path, encoding="utf-8") as f:
        assert pipe_poller(f) is None
