"""Cancel watching for the child processes: a `cancel` line, the end of stdin or a broken handle cancels the run.

On Windows a thread blocked in a read on the stdin pipe hangs the main thread when it loads a native library
(its start-up queries the std handles), so there the pipe is polled and only bytes already waiting are read.
"""
import os
import sys
import threading
import time

POLL_SECONDS = 0.2
_CANCEL = b"cancel"
_FILE_TYPE_PIPE = 3


def poll_lines(peek, read, *, sleep=time.sleep, interval=POLL_SECONDS):
    """Return when the run should cancel; `peek()` counts the bytes waiting and `read(n)` takes at most n of them."""
    buffer = b""
    try:
        while True:
            waiting = peek()
            if waiting <= 0:
                sleep(interval)
                continue
            data = read(waiting)
            if not data:
                return
            buffer += data
            *lines, buffer = buffer.split(b"\n")
            if any(line.strip() == _CANCEL for line in lines):
                return
    except (OSError, ValueError):
        return


def pipe_poller(stdin):
    """(peek, read) over `stdin` when it is a pipe on Windows, else None."""
    if sys.platform != "win32":
        return None
    import _winapi
    import msvcrt
    try:
        fd = stdin.fileno()
        handle = msvcrt.get_osfhandle(fd)
        if _winapi.GetFileType(handle) != _FILE_TYPE_PIPE:
            return None
    except (OSError, ValueError, AttributeError):
        return None
    return (lambda: _winapi.PeekNamedPipe(handle, 0)[0]), (lambda n: os.read(fd, n))


def _read_lines(stdin):
    try:
        for line in stdin:
            if line.strip() == "cancel":
                break
    except (OSError, ValueError):
        pass


def watch_stdin(stdin, on_cancel):
    """Start a daemon thread that calls `on_cancel` once when `stdin` asks for the run to stop."""
    def watch():
        poller = pipe_poller(stdin)
        if poller is None:
            _read_lines(stdin)
        else:
            poll_lines(*poller)
        on_cancel()
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    return thread
