"""Disk-size text and a worker-measured size cache for the Process tab, with no Qt."""
import math
from pathlib import Path

from app.messages import MESSAGES
from core.session_storage import campaign_size, session_size

KB = 1024
MB = KB * KB
GB = MB * KB


def format_size(n):
    """Bytes as Windows Explorer would write them: KB rounded up, then MB and GB to one decimal."""
    if n <= 0:
        return "0 KB"
    if n < MB:
        return f"{math.ceil(n / KB)} KB"
    if n < GB:
        return f"{n / MB:.1f} MB"
    return f"{n / GB:.1f} GB"


class SessionSizes:
    """Measures sessions and their campaign through `submit(fn)`, which returns a future with `done()` and `result()`.

    Only the newest request is ever shown: a result from an older one is dropped.
    """

    def __init__(self, submit, *, measure_session=session_size, measure_campaign=campaign_size):
        self._submit = submit
        self._measure_session = measure_session
        self._measure_campaign = measure_campaign
        self._campaign = None
        self._future = None
        self._failed = False
        self._sessions = {}
        self._total = None

    def request(self, campaign_dir, session_paths):
        """Forget what is shown and measure again; None for the campaign means there is nothing to measure."""
        self._future = None
        self._failed = False
        self._sessions = {}
        self._total = None
        self._campaign = campaign_dir
        if campaign_dir is None:
            return
        paths = [Path(p) for p in session_paths]

        def measure():
            return {p: self._measure_session(p) for p in paths}, self._measure_campaign(campaign_dir)

        self._future = self._submit(measure)

    def poll(self):
        if self._future is None or not self._future.done():
            return
        future, self._future = self._future, None
        try:
            self._sessions, self._total = future.result()
        except Exception:
            self._failed = True

    def size_of(self, path):
        return self._sessions.get(Path(path))

    def campaign_text(self):
        if self._campaign is None:
            return ""
        if self._failed:
            return MESSAGES["storage_campaign_unknown"]
        if self._total is None:
            return MESSAGES["storage_campaign_working"]
        size = format_size(self._total.total).replace(" ", "\u00a0")  # the caption wraps; keep the unit with it
        return MESSAGES["storage_campaign_total"].format(size=size)
