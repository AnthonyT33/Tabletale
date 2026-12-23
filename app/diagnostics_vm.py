"""All behaviour of the Copy diagnostics button, with no Qt: the view calls these methods and renders the state."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from app.diagnostics import collect_facts, report_text
from app.messages import MESSAGES


@dataclass(frozen=True)
class DiagnosticsState:
    enabled: bool = True
    status: str = ""


class DiagnosticsViewModel:
    """`copy_text(text)` puts text on the clipboard and returns whether it took it.

    `collect()` gathers the facts and runs through `submit(fn)`, which returns a future with `done()` and
    `result()`. The default is a worker of its own, so a busy storage job cannot hold the report back.
    """

    def __init__(self, store, copy_text, *, collect=collect_facts, submit=None):
        self._store = store
        self._copy_text = copy_text
        self._collect = collect
        self._submit = submit or ThreadPoolExecutor(max_workers=1).submit
        self._job = None
        self._status = ""

    def copy(self):
        if self._job is None:
            self._status = MESSAGES["diagnostics_working"]
            self._job = self._submit(self._collect)

    def state(self):
        return DiagnosticsState(self._job is None, self._status)

    def tick(self):
        """Copy the report once the facts have arrived, on the caller's thread; returns the state."""
        if self._job is not None and self._job.done():
            job, self._job = self._job, None
            self._status = MESSAGES["diagnostics_copied" if self._copy(job) else "diagnostics_failed"]
        return self.state()

    def _copy(self, job):
        try:
            return self._copy_text(report_text(job.result(), self._store.last()))
        except Exception:
            return False
