"""All behaviour of the Import recording dialog, with no Qt: the view calls these methods and renders `tick`."""
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.child_log import failure_trace, ignore_error, import_log_path
from app.messages import MESSAGES
from app.paths import CampaignNameError, check_campaign_name
from app.process_outcomes import report_failure
from core.session import SESSIONS_DIR

IMPORT_EXTENSIONS = (".m4a", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".opus", ".wma", ".aiff", ".mkv", ".mp4",
                     ".mov", ".webm", ".avi")
CANCEL_GRACE = 10.0  # seconds the child gets to stop after a cancel before it is killed
BAR_FULL = 1000
NAME_FORMAT = "%Y-%m-%d_%H%M"
START_FORMAT = "%Y-%m-%d %H:%M"
FUTURE_SLACK = 24 * 3600  # seconds past now a start time may be, to forgive a clock that is a little off
NAME_MESSAGES = {"campaign_empty": "import_name_empty", "campaign_long": "import_name_long",
                 "campaign_invalid": "import_name_invalid"}
ERROR_MESSAGES = {"decoder_missing": "import_decoder_missing", "disk_full": "import_disk_full",
                  "disk": "import_disk"}
FILE_ERRORS = {"unreadable": "import_unreadable", "no_audio": "import_no_audio"}


def import_filter():
    """The file picker's filter for every recording the app can import."""
    return f"{MESSAGES['import_filter']} ({' '.join('*' + e for e in IMPORT_EXTENSIONS)})"


@dataclass(frozen=True)
class ImportState:
    intro: str = ""
    files: list = field(default_factory=list)
    name: str = ""
    running: bool = False
    choose_enabled: bool = True
    name_enabled: bool = True
    import_enabled: bool = False
    cancel_enabled: bool = True
    progress: int = 0
    status: str = ""
    close_now: bool = False
    start: str = ""
    start_enabled: bool = False
    start_hint: str = ""
    start_note: str = ""


class _Done:
    """A finished future for the default `submit`, which runs the function at once."""

    def __init__(self, fn):
        self._value = self._error = None
        try:
            self._value = fn()
        except Exception as caught:
            self._error = caught

    def done(self):
        return True

    def result(self):
        if self._error is not None:
            raise self._error
        return self._value


def _no_duration(path):
    return None


def _usable_length(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            and value > 0)


class _Run:
    """One running import child and what it has reported so far."""

    def __init__(self, runner):
        self.runner = runner
        self.terminal = None
        self.progress = None
        self.cancelling = False
        self.cancel_at = None
        self.killed = False


class ImportViewModel:
    """`make_runner()` returns a runner with `start_args`; `on_imported(session_folder)` hears of a new session.

    `mtime(path)` is the file's modified time; `local_time(epoch)` and `epoch_of(naive_local_datetime)` convert
    between an epoch and the local clock; `clock()` is now. `duration(path)` returns a file's length in seconds
    or None (it may raise) and runs through `submit(fn)`, which returns a future with `done()` and `result()`.
    `on_error(area, kind, exit_code=None, trace=())` is told of each import that failed.
    """

    def __init__(self, campaign_dir, make_runner, on_imported, *, mtime=os.path.getmtime,
                 local_time=datetime.fromtimestamp, duration=_no_duration, submit=_Done, clock=time.time,
                 epoch_of=datetime.timestamp, is_dir=os.path.isdir, on_error=ignore_error):
        self._on_error = on_error
        self._campaign_dir = Path(campaign_dir)
        self._make_runner = make_runner
        self._on_imported = on_imported
        self._mtime = mtime
        self._local_time = local_time
        self._duration = duration
        self._submit = submit
        self._clock = clock
        self._epoch_of = epoch_of
        self._is_dir = is_dir
        self._files = []
        self._probe = None
        self._saved = None
        self._epoch = None
        self._start = ""
        self._start_edited = False
        self._start_note = ""
        self._name_edited = False
        self._name = ""
        self._status = ""
        self._run = None
        self._closing = False
        self._close_now = False

    def _running(self):
        return self._run is not None

    def choose_files(self, paths):
        """Replace the list with these files, oldest first, and start working out when the first one began."""
        paths = [os.path.abspath(p) for p in paths]
        if not paths or self._running():
            return
        for path in paths:
            refusal = self._refusal(path)
            if refusal:
                self._status = refusal
                return
        times = []
        for path in paths:
            try:
                times.append(self._mtime(path))
            except OSError:
                self._status = MESSAGES["import_file_missing"].format(file=Path(path).name)
                return
        ordered = sorted(zip(times, paths), key=lambda item: (item[0], Path(item[1]).name.casefold()))
        self._files = [path for _, path in ordered]
        self._saved = ordered[0][0]
        self._epoch = None
        self._start = ""
        self._start_edited = False
        self._start_note = ""
        self._name = ""
        self._name_edited = False
        self._status = ""
        first = self._files[0]
        self._probe = self._submit(lambda: self._duration(first))
        self._settle()

    def _refusal(self, path):
        name, suffix = Path(path).name, Path(path).suffix.lower()
        if self._is_dir(path):
            return MESSAGES["import_folder"].format(file=name)
        if not suffix:
            return MESSAGES["import_no_type"].format(file=name)
        if suffix not in IMPORT_EXTENSIONS:
            return MESSAGES["import_wrong_type"].format(file=name, type=suffix)
        return ""

    def set_name(self, text):
        self._name = text
        self._name_edited = True

    def set_start(self, text):
        if self._running() or not self._files or self._pending():
            return
        self._start = text
        self._start_edited = True
        self._start_note = ""
        parsed = self._parse(text)
        if parsed is not None and not self._name_edited:
            self._name = parsed.strftime(NAME_FORMAT)

    def _pending(self):
        return self._probe is not None

    def _settle(self):
        """Take the length once the probe has finished; a probe from replaced files is never looked at."""
        if self._probe is None or not self._probe.done():
            return
        probe, self._probe = self._probe, None
        try:
            length = probe.result()
        except Exception:
            length = None
        if _usable_length(length):
            self._epoch = self._saved - length
        else:
            self._epoch = self._saved
            self._start_note = MESSAGES["import_start_from_file_time"].format(file=Path(self._files[0]).name)
        if not self._name_edited:
            self._name = self._format(self._epoch, NAME_FORMAT)

    def _format(self, epoch, pattern):
        try:
            return self._local_time(epoch).strftime(pattern)
        except (OverflowError, OSError, ValueError):
            return ""

    @staticmethod
    def _parse(text):
        try:
            return datetime.strptime(text.strip(), START_FORMAT)
        except ValueError:
            return None

    def _start_epoch(self):
        """The epoch to import at, or the message key that says why it can't be used."""
        now = self._clock()
        if not self._start_edited:
            return self._in_range(self._epoch, now)
        parsed = self._parse(self._start)
        if parsed is None:
            return None, "import_start_invalid"
        if parsed > self._local_time(now + FUTURE_SLACK):
            return None, "import_start_future"
        try:
            epoch = self._epoch_of(parsed)
        except (OverflowError, OSError, ValueError):
            return None, "import_start_too_early"
        return self._in_range(epoch, now)

    @staticmethod
    def _in_range(epoch, now):
        if epoch > now + FUTURE_SLACK:
            return None, "import_start_future"
        if epoch < 0:
            return None, "import_start_too_early"
        return epoch, None

    def start(self):
        self._settle()
        if self._running() or not self._files or self._pending():
            return
        epoch, problem = self._start_epoch()
        if problem is not None:
            self._status = MESSAGES[problem]
            return
        try:
            name = check_campaign_name(self._name)
        except CampaignNameError as e:
            self._status = MESSAGES[NAME_MESSAGES[str(e)]]
            return
        runner = self._make_runner()
        try:
            runner.start_args([str(self._campaign_dir), name, repr(float(epoch)), *self._files],
                              log_path=import_log_path(self._campaign_dir))
        except OSError as exc:
            self._status = MESSAGES["import_start_failed"]
            self._on_error("import", "start_failed", trace=failure_trace(exc))
            return
        self._status = ""
        self._run = _Run(runner)

    def cancel(self, now):
        run = self._run
        if run is not None and not run.cancelling:
            run.runner.cancel()
            run.cancelling = True
            run.cancel_at = now

    def request_close(self):
        """True when the dialog can close now; while running it asks the child to stop and closes once it has."""
        if not self._running():
            return True
        self._closing = True
        if not self._run.cancelling:
            self._run.runner.cancel()
            self._run.cancelling = True
        return False

    def tick(self, now):
        self._settle()
        run = self._run
        if run is not None:
            if run.cancelling and run.cancel_at is None:
                run.cancel_at = now
            events, finished = run.runner.poll()
            for event in events:
                self._apply(event)
            if finished:
                self._finish()
            elif run.cancel_at is not None and not run.killed and now - run.cancel_at >= CANCEL_GRACE:
                run.killed = True
                run.runner.kill()
        return self._state()

    def _apply(self, event):
        run = self._run
        if event["type"] == "progress":
            done, total = event["done"], event["total"]
            run.progress = None if total <= 0 else round(BAR_FULL * max(0.0, min(done / total, 1)))
        else:
            run.terminal = run.terminal or event

    def _finish(self):
        run, self._run = self._run, None
        terminal = run.terminal
        report_failure(self._on_error, "import", run, terminal)
        if terminal is not None and terminal["type"] == "done":
            self._status = ""
            self._close_now = True
            self._on_imported(self._campaign_dir / SESSIONS_DIR / terminal["folder"])
            return
        self._status = self._failure(terminal)
        self._close_now = self._closing

    def _failure(self, terminal):
        if terminal is None:
            return MESSAGES["import_failed"]
        if terminal["type"] == "cancelled":
            return MESSAGES["import_cancelled"]
        kind, index = terminal["kind"], terminal["file"]
        if kind in FILE_ERRORS and isinstance(index, int) and 0 <= index < len(self._files):
            return MESSAGES[FILE_ERRORS[kind]].format(file=Path(self._files[index]).name)
        return MESSAGES[ERROR_MESSAGES.get(kind, "import_failed")]

    def _state(self):
        run = self._run
        if run is None:
            status, progress = self._status, 0
        else:
            status = MESSAGES["import_stopping" if run.cancelling else "import_running"]
            progress = run.progress
        idle = run is None
        ready = idle and bool(self._files) and not self._pending()
        if self._start_edited:
            start = self._start
        else:
            start = "" if self._epoch is None else self._format(self._epoch, START_FORMAT)
        return ImportState(
            intro=MESSAGES["import_intro"].format(campaign=self._campaign_dir.name),
            files=[Path(path).name for path in self._files], name=self._name, running=not idle,
            choose_enabled=idle, name_enabled=idle, import_enabled=ready,
            cancel_enabled=idle or not run.cancelling, progress=progress, status=status,
            close_now=self._close_now, start=start, start_enabled=ready,
            start_hint=MESSAGES["import_start_working" if self._pending() else "import_start_format"],
            start_note=self._start_note)
