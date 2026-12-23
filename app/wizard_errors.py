"""The cause of one wizard attempt's failure, held until the UI thread reports it; no Qt."""
from app.child_log import failure_trace


class Attempt:
    """One per attempt, so a retry can never report an earlier one's trace or exit code.

    `note` may run on the worker thread; the report methods are for the UI thread only.
    """

    def __init__(self, on_error):
        self._on_error = on_error
        self._noted = False
        self._exit_code = None
        self._trace = ()

    def note(self, exc, exit_code=None):
        self._noted = True
        self._exit_code = exit_code
        self._trace = () if exc is None else failure_trace(exc)

    def report(self, kind):
        """`kind` is the key of the message the page shows."""
        self._on_error("wizard", kind, exit_code=self._exit_code, trace=self._trace)

    def report_if_noted(self, kind):
        """For a job whose result alone does not say that it failed."""
        if self._noted:
            self.report(kind)
