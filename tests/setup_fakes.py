"""Fakes for the first-run setup runner and window: a scripted child, spawn and guard, and a scripted job."""
import importlib
import threading

HOLD_S = 1.0


class _Pipe:
    def __init__(self, proc):
        self.proc = proc
        self.closed = False

    def readline(self, size=-1):
        proc = self.proc
        if proc.on_read:
            hook, proc.on_read = proc.on_read, None
            hook()
        if not proc.pending:
            if proc.block:
                proc.blocked.set()
                proc.release.wait(10)
            return ""
        limit = len(proc.pending) if size is None or size < 0 else size
        newline = proc.pending.find("\n") + 1
        end = newline if 0 < newline <= limit else min(limit, len(proc.pending))
        line, proc.pending = proc.pending[:end], proc.pending[end:]
        return line

    def close(self):
        self.closed = True


class FakeProc:
    """A child that prints `lines` (raw text, terminators included) and exits with `code`.

    `block` makes readline wait, after the lines, until `release` is set or the proc is killed.
    `hold_kill` delays that release after a kill so a test can look at the stopping state first.
    """

    def __init__(self, lines=(), code=0, block=False, hold_kill=False, on_wait=None, on_read=None):
        self.pending = "".join(lines)
        self.code = code
        self.block = block
        self.hold_kill = hold_kill
        self.on_wait = on_wait
        self.on_read = on_read
        self.blocked = threading.Event()
        self.release = threading.Event()
        self.kills = 0
        self.exited = False
        self.returncode = None
        self.stdout = _Pipe(self)
        self.pid = 4242

    def kill(self):
        self.kills += 1
        if self.hold_kill:
            timer = threading.Timer(HOLD_S, self.release.set)
            timer.daemon = True
            timer.start()
        else:
            self.release.set()

    def wait(self, timeout=None):
        if self.on_wait:
            self.on_wait()
        self.exited = True
        self.returncode = -9 if self.block and self.kills else self.code
        return self.returncode

    def poll(self):
        return self.returncode if self.exited else None


class FakeGuard:
    def __init__(self, proc):
        self.proc = proc
        self.closes = 0

    def close(self):
        self.closes += 1
        self.proc.kill()


class Rig:
    """The spawn, guard and resume seams of SetupJob: `script` holds one FakeProc or exception per spawn.

    `events` records "spawn", "guard" (or "guard-error") and "resume" in the order the job used them.
    """

    def __init__(self, lay, script, guard_error=None):
        self.lay = lay
        self.script = list(script)
        self.guard_error = guard_error
        self.spawned = []
        self.snapshots = []
        self.procs = []
        self.guards = []
        self.resumed = []
        self.events = []

    def spawn(self, step):
        previous = self.procs[-1] if self.procs else None
        self.snapshots.append((previous is None or previous.exited, self.lay.marker.exists()))
        self.spawned.append(step)
        if len(self.spawned) > len(self.script):
            raise RuntimeError("a step was spawned that the test did not script")
        item = self.script[len(self.spawned) - 1]
        if isinstance(item, BaseException):
            raise item
        self.procs.append(item)
        self.events.append("spawn")
        return item

    def guard(self, proc):
        if self.guard_error:
            self.events.append("guard-error")
            raise self.guard_error
        guard = FakeGuard(proc)
        self.guards.append(guard)
        self.events.append("guard")
        return guard

    def resume(self, proc):
        self.resumed.append(proc)
        self.events.append("resume")


def make_state(phase="running", **over):
    sj = importlib.import_module("core.setup_job")
    text = sj.TEXT
    fields = dict(phase=phase, step=2, title=text["title_first"], intro=text["intro_first"],
                  status=text["step_tool"], step_label="Step 2 of 3", message="", log_path=None)
    fields.update(over)
    return sj.SetupState(**fields)


class FakeJob:
    """A job whose drain() hands out scripted (state, lines) batches, then repeats the last state."""

    def __init__(self, state=None, lay=None):
        self.lay = lay
        self.current = state if state is not None else make_state()
        self.queue = []
        self.after_retry = make_state()
        self.cancel_result = True
        self.start_calls = 0
        self.cancel_calls = 0
        self.retry_calls = 0

    def push(self, state, *lines):
        self.queue.append((state, tuple(lines)))

    def start(self):
        self.start_calls += 1

    def drain(self):
        if self.queue:
            self.current, lines = self.queue.pop(0)
            return self.current, lines
        return self.current, ()

    def cancel(self):
        self.cancel_calls += 1
        return self.cancel_result

    def retry(self):
        self.retry_calls += 1
        self.queue.clear()
        self.current = self.after_retry
        return True
