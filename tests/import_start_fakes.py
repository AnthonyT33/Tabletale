"""Fakes for the import start time: a hand-completed probe queue, a UTC+2 clock pair and a harness that wires them in."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from import_fakes import ImportHarness

PLUS_TWO = timezone(timedelta(hours=2))
ORIGIN = datetime(1970, 1, 1, 2, 0)


def local_utc2(epoch):
    return ORIGIN + timedelta(seconds=epoch)


def epoch_utc2(naive):
    return (naive - ORIGIN).total_seconds()


def at(year, month, day, hour, minute):
    """The epoch of a UTC+2 wall-clock time, worked out by the standard library rather than by the seams under test."""
    return datetime(year, month, day, hour, minute, tzinfo=PLUS_TWO).timestamp()


T0 = at(2026, 12, 16, 19, 30)


class ManualFuture:
    def __init__(self, fn):
        self.fn = fn
        self.finished = False
        self.value = None
        self.error = None

    def run(self):
        try:
            self.value = self.fn()
        except Exception as caught:
            self.error = caught
        self.finished = True

    def done(self):
        return self.finished

    def result(self):
        if not self.finished:
            raise RuntimeError("result() asked of a probe that has not finished")
        if self.error is not None:
            raise self.error
        return self.value


class ManualSubmit:
    """Records each submitted function; the test runs them, in any order, with `complete`."""

    def __init__(self):
        self.calls = []

    def __call__(self, fn):
        future = ManualFuture(fn)
        self.calls.append(future)
        return future

    def complete(self, index=-1):
        self.calls[index].run()


class StartHarness(ImportHarness):
    """An ImportHarness whose length probe, clock and local-time conversion are all under the test's hand.

    `lengths` maps a file name to what the probe returns for it: a number, None, or an exception to raise.
    """

    def __init__(self, tmp_path, *, lengths=None, now=T0, start_error=None, **seams):
        self.submit = ManualSubmit()
        self.lengths = dict(lengths or {})
        self.duration_calls = []
        seams = {"duration": self.duration, "submit": self.submit, "clock": lambda: now,
                 "local_time": local_utc2, "epoch_of": epoch_utc2, **seams}
        super().__init__(tmp_path, start_error=start_error, **seams)

    def duration(self, path):
        name = Path(str(path)).name
        self.duration_calls.append(name)
        value = self.lengths.get(name)
        if isinstance(value, BaseException):
            raise value
        return value

    def pick(self, *entries):
        self.choose(*entries)

    def probe(self, index=-1):
        self.submit.complete(index)
        return self.tick()

    def choose_probed(self, *entries):
        self.pick(*entries)
        return self.probe()

    def go(self):
        self.vm.start()
        return self.tick()
