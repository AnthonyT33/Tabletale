import threading

BUDGET = 50
CANCEL = b"cancel\n"


class Exhausted(BaseException):
    """Raised once the loop under test has polled or slept `BUDGET` times: it is still going."""


class ReadReturnsEmpty:
    """A script item: bytes appear to wait, but the read that follows returns end of input."""


class ReadRaises:
    """A script item: bytes appear to wait, but the read that follows raises `error`."""

    def __init__(self, error):
        self.error = error


class ScriptedPipe:
    """`peek`, `read` and `sleep` for `poll_lines`, driven by one script.

    Each script item is consumed by one peek: bytes arrive and wait, 0 means nothing new, an exception
    instance is raised, and `ReadReturnsEmpty` / `ReadRaises` make the next read misbehave. Once the script is
    used up every peek reports whatever still waits. `read` fails the test if nothing is waiting, if the
    last peek reported 0, or if it asks for more than is waiting.
    """

    def __init__(self, script):
        self.script = list(script)
        self.waiting = b""
        self.last_peek = 0
        self.read_outcome = None
        self.peeks = 0
        self.reads = []
        self.sleeps = []

    def peek(self):
        self.peeks += 1
        if self.peeks > BUDGET:
            raise Exhausted
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, BaseException):
                raise item
            if isinstance(item, (ReadReturnsEmpty, ReadRaises)):
                self.read_outcome = item
                self.waiting += b"x"
            elif isinstance(item, bytes):
                self.waiting += item
        self.last_peek = len(self.waiting)
        return self.last_peek

    def read(self, n):
        self.reads.append(n)
        assert self.last_peek > 0 and self.waiting, "read called while the last peek reported nothing waiting"
        assert 0 < n <= len(self.waiting), f"read asked for {n} bytes with {len(self.waiting)} waiting"
        outcome, self.read_outcome = self.read_outcome, None
        if isinstance(outcome, ReadReturnsEmpty):
            return b""
        if isinstance(outcome, ReadRaises):
            raise outcome.error
        got, self.waiting = self.waiting[:n], self.waiting[n:]
        self.last_peek = 0
        return got

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if len(self.sleeps) > BUDGET:
            raise Exhausted


def run_poll(script, **kwargs):
    """Runs `poll_lines` over a script; returns ('returned' | 'polling', the ScriptedPipe)."""
    from app.child_stdin import poll_lines
    pipe = ScriptedPipe(script)
    try:
        poll_lines(pipe.peek, pipe.read, sleep=pipe.sleep, **kwargs)
    except Exhausted:
        return "polling", pipe
    return "returned", pipe


class TriggeredPoller:
    """A stand-in for `app.child_stdin.pipe_poller` that reports nothing waiting until `go` is set,
    then delivers one `cancel` line."""

    def __init__(self):
        self.go = threading.Event()
        self.delivered = False
        self.asked_with = []

    def __call__(self, stdin):
        self.asked_with.append(stdin)
        return self.peek, self.read

    def peek(self):
        return len(CANCEL) if self.go.is_set() and not self.delivered else 0

    def read(self, n):
        self.delivered = True
        return CANCEL[:n]
