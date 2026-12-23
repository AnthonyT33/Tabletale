"""The recording session controller: opens the devices and writers and reports what the UI shows."""
import datetime
import errno
import json
import threading
import time
from collections import namedtuple
from pathlib import Path

from core.levels import PreflightCheck, SilenceAlarm
from core.recorder import TrackWriter
from core.session import MANIFEST, SESSIONS_DIR, TRACKS, Manifest, new_session_folder

CHUNK_SECONDS = 60

Poll = namedtuple("Poll", "levels preflight alarms errors")


def classify(exc):
    """The kind of failure a dead writer thread reports: disk_full, disk or writer."""
    if isinstance(exc, OSError):
        return "disk_full" if exc.errno == errno.ENOSPC else "disk"
    return "writer"


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_ended(session_dir):
    """True only when the manifest is a JSON object whose `ended` is exactly true; unreadable counts as not ended."""
    try:
        with open(session_dir / MANIFEST, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("ended") is True


class RecordingSession:
    """Records one run of a session. Device threads call `push`; the UI thread calls `poll` and `stop`.

    `source` opens the devices (see core.devices.PyAudioSource); `clock` stamps every pushed block
    and must be the same monotonic clock the caller passes to `poll`. `wall_clock` gives the epoch
    time a resumed session's offset is measured against.
    """

    def __init__(self, campaign_dir, *, source, encoder, chunk_seconds=CHUNK_SECONDS,
                 clock=time.monotonic, local_now=datetime.datetime.now, wall_clock=time.time):
        self.campaign_dir = campaign_dir
        self.source = source
        self.encoder = encoder
        self.chunk_seconds = chunk_seconds
        self.clock = clock
        self.local_now = local_now
        self.wall_clock = wall_clock
        self.state = "new"
        self.session_dir = None
        self.run_start = None
        self._run_offset = 0.0
        self._paused_at = 0.0
        self.devices = None
        self._manifest = None
        self._writers = {}
        self._started = []
        self._preflight = None
        self._alarm = None
        self._events = []
        self._mailbox = {}
        self._mailbox_lock = threading.Lock()
        self._reported = set()
        self._undelivered = []

    def start(self, resume_dir=None):
        """Open the devices and begin recording; returns the session folder, new or resumed."""
        if self.state != "new":
            raise RuntimeError(f"cannot start a session that is {self.state}")
        if resume_dir is not None:
            resume_dir = Path(resume_dir)
            if (resume_dir.parent != self.campaign_dir / SESSIONS_DIR
                    or resume_dir.name in ("", ".", "..")
                    or not (resume_dir / MANIFEST).is_file()):
                raise ValueError(f"{resume_dir} is not a session of this campaign")
            if _is_ended(resume_dir):
                raise ValueError(f"{resume_dir} was already finished and cannot be resumed")
        found = self.source.open(self._push)
        try:
            self.session_dir = resume_dir if resume_dir is not None else self._make_session_dir()
            self._manifest = Manifest(self.session_dir, self.chunk_seconds)
            self._begin_run(found, 0.0 if resume_dir is None else self._resume_offset())
        except BaseException:
            self._abandon(resumed=resume_dir is not None)
            raise
        return self.session_dir

    def pause(self):
        """End the current run without ending the session; returns writer failures. Only from recording."""
        if self.state != "recording":
            return []
        self.source.close()
        for writer in self._writers.values():
            writer.stop()
        errors = self._new_errors()
        paused_at = round(max(self._run_offset, self._last_chunk_end()), 3)
        self.state = "paused"
        self._paused_at = paused_at
        try:
            self._manifest.pause(paused_at)
        except OSError:
            self._undelivered += errors
            raise
        finally:
            with self._mailbox_lock:
                self._mailbox.clear()
        return errors

    def unpause(self):
        """Start a new run at the pause; on any failure the session stays paused and the manifest is unchanged."""
        if self.state != "paused":
            return
        runs = len(self._manifest.data["runs"])
        previous = dict(self._writers)
        found = self.source.open(self._push)
        try:
            self._begin_run(found, self._resume_offset())
        except BaseException:
            self.source.close()
            self._discard_run()
            self._writers = previous
            self._manifest.truncate_runs(runs)
            raise

    def poll(self, now):
        """Levels, pre-flight status, alarm events and writer failures for the UI thread."""
        if self.state != "recording":
            return Poll({track: None for track in TRACKS}, None, [], self._take_undelivered())
        self._events.clear()
        self._alarm.tick(now)
        alarms = list(self._events)
        with self._mailbox_lock:
            levels = {track: self._mailbox.get(track) for track in TRACKS}
        return Poll(levels, self._preflight.status(now), alarms, self._take_undelivered() + self._new_errors())

    def elapsed(self, now):
        """The position on the session timeline: frozen at the pause marker while paused, 0 otherwise."""
        if self.state == "recording":
            return self._run_offset + now - self.run_start
        if self.state == "paused":
            return self._paused_at
        return 0.0

    def stop(self):
        """Close the devices, flush the writers and mark the session ended; returns writer failures."""
        if self.state not in ("recording", "paused"):
            return []
        was_recording = self.state == "recording"
        self.state = "stopped"
        if was_recording:
            self.source.close()
            for writer in self._writers.values():
                writer.stop()
        errors = self._take_undelivered() + self._new_errors()
        self._manifest.end()
        return errors

    def _push(self, track, data):
        self._writers[track].push(self.clock(), data)

    def _on_level(self, track, t, peak, rms):
        self._preflight.observe(track, t, rms)
        self._alarm.observe(track, t, rms)
        with self._mailbox_lock:
            self._mailbox[track] = (peak, t)

    def _add_chunk(self, track, entry, path):
        self._manifest.add_chunk(track, entry)

    def _make_session_dir(self):
        return new_session_folder(self.campaign_dir, self.local_now().strftime("%Y-%m-%d_%H%M"))

    def _begin_run(self, found, run_offset):
        """Build the writers, record the run, restart the pre-flight and alarm, then start writers and devices."""
        self._started = []
        for track in TRACKS:
            _, rate, channels = found[track]
            self._writers[track] = TrackWriter(
                track, rate, channels, self.session_dir, self._manifest.data["chunk_seconds"],
                self._manifest.next_index(), run_offset, self._add_chunk, encoder=self.encoder,
                clock=self.clock, on_level=self._on_level)
        self._manifest.start_run(run_offset, self.wall_clock())
        self._run_offset = round(run_offset, 3)
        self.run_start = self.clock()
        self._preflight = PreflightCheck(self.run_start)
        self._alarm = SilenceAlarm(self.run_start, lambda kind, track, at: self._events.append((kind, track)))
        self._reported = set()
        for track in TRACKS:
            self._writers[track].start(self.run_start)
            self._started.append(self._writers[track])
        self.source.start()
        self._started = []
        self.devices = {track: found[track][0] for track in TRACKS}
        self.state = "recording"

    def _discard_run(self):
        """Stop the writers a failed run started and forget them; the devices must already be closed so no
        callback reaches a writer that is gone."""
        for writer in self._started:
            writer.stop()
        self._started = []
        self._writers = {}

    def _last_chunk_end(self):
        return max((c["start"] + c["duration"] for track in TRACKS for c in self._manifest.data["chunks"][track]),
                   default=0.0)

    def _resume_offset(self):
        """Where a new run starts: the last run's pause marker, else its own wall-clock epoch, else the
        session's; never before the audio already saved."""
        data = self._manifest.data
        last_end = self._last_chunk_end()
        last = data["runs"][-1] if data["runs"] else {}
        paused_at = last.get("paused_at")
        if _is_number(paused_at):
            return max(paused_at, last_end)
        run_epoch, run_offset = last.get("started_epoch"), last.get("start_offset")
        if _is_number(run_epoch) and _is_number(run_offset):
            return max(run_offset + self.wall_clock() - run_epoch, last_end, 0.0)
        return max(self.wall_clock() - data["session_start_epoch"], last_end, 0.0)

    def _new_errors(self):
        errors = []
        for track in TRACKS:
            writer = self._writers[track]
            if writer.error is not None and track not in self._reported:
                self._reported.add(track)
                errors.append((classify(writer.error), track))
        return errors

    def _take_undelivered(self):
        """Failures found by a pause that raised, handed to the caller once."""
        errors, self._undelivered = self._undelivered, []
        return errors

    def _abandon(self, resumed):
        """Undo a failed start: release the devices. A fresh session is ended; a resumed one stays resumable."""
        self.source.close()
        self._discard_run()
        if self._manifest is not None and not resumed:
            try:
                self._manifest.end()
            except OSError:
                pass  # the original failure is the one worth reporting
