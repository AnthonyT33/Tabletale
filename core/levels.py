"""What audio levels mean: block metering, the start-of-session pre-flight and the silence alarm."""
import threading

import numpy as np

from core.session import TRACKS

SIGNAL_RMS = 0.003  # about -50 dBFS; provisional until tuned on a real session


def pcm_to_mono(data, channels):
    """int16 PCM bytes to a float32 mono block in [-1, 1], averaging interleaved channels."""
    block = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        block = block.reshape(-1, channels).mean(axis=1)
    return block


def block_level(mono):
    """(peak, rms) of a mono block as Python floats; an empty block is (0.0, 0.0)."""
    if len(mono) == 0:
        return 0.0, 0.0
    x = np.asarray(mono, dtype=np.float64)
    return float(np.max(np.abs(x))), float(np.sqrt(np.mean(x * x)))


def _check_track(track):
    if track not in TRACKS:
        raise ValueError(f"unknown track {track!r}; expected one of {TRACKS}")


class LevelTap:
    """Keeps each track's latest block peak with the time it arrived; safe to push from audio threads."""

    def __init__(self, clock):
        self._clock = clock
        self.channels = {}
        self._latest = {t: None for t in TRACKS}
        self._lock = threading.Lock()

    def push(self, track, data):
        _check_track(track)
        peak, _ = block_level(pcm_to_mono(data, self.channels.get(track, 1)))
        with self._lock:
            self._latest[track] = (peak, self._clock())

    def latest(self):
        with self._lock:
            return dict(self._latest)


class PreflightCheck:
    """Reports per track whether signal showed up within the first `window` seconds."""

    def __init__(self, started_at, *, window=10.0, threshold=SIGNAL_RMS):
        self.started_at = started_at
        self.deadline = started_at + window
        self.threshold = threshold
        self._passed = {t: False for t in TRACKS}
        self._lock = threading.Lock()

    def observe(self, track, t, rms):
        _check_track(track)
        if rms >= self.threshold and self.started_at <= t <= self.deadline:
            with self._lock:
                self._passed[track] = True

    def status(self, now):
        with self._lock:
            passed = dict(self._passed)
        return {t: "pass" if passed[t] else ("fail" if now > self.deadline else "waiting")
                for t in TRACKS}


class SilenceAlarm:
    """Raises `silent` when one track has been flat for `flat_after` seconds while the other has
    not, and `recovered` when it comes back. Events are emitted only from `tick`."""

    def __init__(self, started_at, on_event, *, flat_after=300.0, threshold=SIGNAL_RMS):
        self.on_event = on_event
        self.flat_after = flat_after
        self.threshold = threshold
        self._last_active = {t: started_at for t in TRACKS}
        self._alarmed = set()
        self._lock = threading.Lock()

    def observe(self, track, t, rms):
        _check_track(track)
        if rms >= self.threshold:
            with self._lock:
                self._last_active[track] = max(self._last_active[track], t)

    def tick(self, now):
        events = []
        with self._lock:
            flat = {t: now - self._last_active[t] >= self.flat_after for t in TRACKS}
            for track in TRACKS:
                other_flat = flat[next(o for o in TRACKS if o != track)]
                if track in self._alarmed:
                    if not flat[track]:
                        self._alarmed.discard(track)
                        events.append(("recovered", track, now))
                elif flat[track] and not other_flat:
                    self._alarmed.add(track)
                    events.append(("silent", track, now))
        for kind, track, at in events:
            try:
                self.on_event(kind, track, at)
            except Exception:
                pass  # a callback bug must not drop a later event or roll back the alarm state
