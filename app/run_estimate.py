"""The whole-run time left, counted down from the child's expected seconds per stage; no Qt, the caller owns the clock."""
from app.step_progress import ETA_REFRESH, time_left_text

STAGE_ORDER = ("mic", "game", "speakers", "render")


class RunEstimate:
    """Fed the first `estimate` line and each stage event; `text(now)` is the phrase, or None while still estimating."""

    def __init__(self):
        self._expected = None
        self._status = {}
        self._started = {}
        self._left = self._left_at = None

    def on_estimate(self, stages):
        if self._expected is None:
            self._expected = dict(stages)

    def on_stage(self, stage, status, now):
        self._status[stage] = status
        if status == "started":
            self._started[stage] = now

    def text(self, now):
        if self._left is None or now - self._left_at >= ETA_REFRESH:
            self._left_at = now
            seconds = self._seconds_left(now)
            self._left = None if seconds is None else time_left_text(seconds)
        return self._left

    def _seconds_left(self, now):
        if self._expected is None or not self._status:
            return None
        total = 0.0
        for stage in STAGE_ORDER:
            status = self._status.get(stage)
            if status in ("done", "cached"):
                continue
            if stage not in self._expected:
                return None
            expected = self._expected[stage]
            total += max(0.0, expected - (now - self._started[stage])) if status == "started" else expected
        return total
