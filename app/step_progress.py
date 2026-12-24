"""Percent, smoothed time left and the stall check for the speaker stage and the mic and game transcription bars; no Qt, and the only clock is the caller's."""
import math

from app.messages import MESSAGES
from core.processing import SPEAKER_STEPS

STALL_AFTER = 600.0  # seconds of silence at a speaker step before the warning
ETA_WARMUP = 30.0  # seconds of a step's progress before any time left is shown
ETA_REFRESH = 30.0  # seconds before a shown time left is recomputed
STALL_STEPS = ("find_speakers", *SPEAKER_STEPS)
COUNTED_STEPS = (*SPEAKER_STEPS, "write_notes")
BAR_STEPS = {"transcribe_mic": "mic", "transcribe_game": "game"}


def _half_up(value):
    return math.floor(value + 0.5)


def time_left_text(seconds):
    """A coarse phrase for `seconds` left: under a minute, about N minutes (nearest 5 past 15), about N hours."""
    if seconds < 60:
        return MESSAGES["time_left_under_minute"]
    if seconds < 90:
        return MESSAGES["time_left_minute"]
    if seconds < 900:
        return MESSAGES["time_left_minutes"].format(minutes=_half_up(seconds / 60))
    if seconds < 3600:
        return MESSAGES["time_left_minutes"].format(minutes=_half_up(seconds / 300) * 5)
    if seconds < 5400:
        return MESSAGES["time_left_hour"]
    return MESSAGES["time_left_hours"].format(hours=_half_up(seconds / 3600))


class StepTracker:
    """What one run's step, step_progress and mic/game bar events say, read back at a time `now` chosen by the caller."""

    def __init__(self):
        self.step = "starting"
        self._reset(None)

    def _reset(self, now):
        self._last = now
        self._first = None
        self._first_done = self._done = self._total = None
        self._left = self._left_at = None

    def on_step(self, step, now):
        self.step = step
        self._reset(now)

    def on_progress(self, done, total, now):
        if self.step in COUNTED_STEPS:
            self._count(done, total, now)

    def on_bar(self, source, done, total, now):
        """A mic or game bar event; it counts only while the matching transcription step runs."""
        if BAR_STEPS.get(self.step) == source:
            self._count(done, total, now)

    def _count(self, done, total, now):
        if total <= 0 or done < 0:
            return
        if self._first is None:
            self._first, self._first_done = now, done
        self._last, self._done, self._total = now, done, total

    def stall_minutes(self, now):
        """Whole minutes without a step or progress event once past `STALL_AFTER` at a speaker step, else None."""
        if self.step not in STALL_STEPS or now - self._last < STALL_AFTER:
            return None
        return int((now - self._last) // 60)

    def detail(self, now, with_left):
        """The percent, with the time left after it when asked for and known; "" outside the counted steps."""
        if self._total is None:
            return ""
        percent = int(100 * min(self._done, self._total) // self._total)
        left = self._time_left(now) if with_left and self._done < self._total else None
        if left is None:
            return MESSAGES["process_step_percent"].format(percent=percent)
        return MESSAGES["process_step_percent_left"].format(percent=percent, left=left)

    def _time_left(self, now):
        if now - self._first < ETA_WARMUP or self._done <= self._first_done:
            return None
        if self._left_at is None or now - self._left_at >= ETA_REFRESH:
            self._left_at = now
            self._left = self._estimate(now)
        return self._left

    def _estimate(self, now):
        if self._last <= self._first:
            return None
        rate = (self._done - self._first_done) / (self._last - self._first)
        return time_left_text(max(0.0, (self._total - self._done) / rate - (now - self._last)))
