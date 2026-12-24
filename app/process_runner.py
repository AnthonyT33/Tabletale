"""Runs the processing child and turns its stdout lines into validated events; no Qt."""
import contextlib
import json
import math
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from app.child_log import clean_trace, open_log, processing_log_path, stderr_lines
from app.paths import project_root
from core.processing import STEPS
from core.session import is_single_component

CHILD = (sys.executable, "-m", "app.process_job")
IMPORT_CHILD = (sys.executable, "-m", "app.import_job")
NOTES_CHILD = (sys.executable, "-m", "app.notes_job")
NOTES_STEPS = ("start_ai", "write_notes", "write_recap", "save_notes")
NOTES_COUNTS = ("created", "updated", "facts", "hooks", "skipped", "unusable")
CREATE_NO_WINDOW = 0x08000000
STAGE_NAMES = ("mic", "game", "speakers", "render")
STATUSES = ("started", "cached", "done")
VOICES_KEYS = ("found", "min", "max", "notes", "players")


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _with_trace(event, data):
    trace = clean_trace(data.get("trace"))
    return {**event, "trace": trace} if trace else event


def parse_event(line):
    """The event a child line holds, or None when it is not a well-formed protocol line."""
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "stage" and data.get("stage") in STAGE_NAMES and data.get("status") in STATUSES:
        return {"type": kind, "stage": data["stage"], "status": data["status"]}
    if kind == "progress" and data.get("stage") in ("mic", "game") and _number(data.get("done")) \
            and _number(data.get("total")):
        return {"type": kind, "stage": data["stage"], "done": data["done"], "total": data["total"]}
    if kind == "step" and isinstance(data.get("step"), str) and data["step"] in STEPS:
        return {"type": kind, "step": data["step"]}
    if kind == "step_progress" and _count(data.get("done")) and _count(data.get("total")) and data["total"] >= 1:
        return {"type": kind, "done": data["done"], "total": data["total"]}
    if kind == "skipped" and isinstance(data.get("file"), str):
        return {"type": kind, "file": data["file"]}
    if kind == "voices" and all(_count(data.get(key)) for key in VOICES_KEYS) and data["min"] <= data["max"]:
        return {"type": kind, **{key: data[key] for key in VOICES_KEYS}}
    stages = data.get("stages")
    if kind == "estimate" and isinstance(stages, dict) and all(
            name in STAGE_NAMES and _number(seconds) and seconds >= 0 for name, seconds in stages.items()):
        return {"type": kind, "stages": stages}
    if kind in ("done", "cancelled"):
        return {"type": kind}
    if kind == "error" and isinstance(data.get("kind"), str):
        return _with_trace({"type": kind, "kind": data["kind"]}, data)
    return None


def parse_notes_event(line):
    """The event a notes child line holds, or None; its steps and its counted `done` differ from processing's."""
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "step":
        return {"type": kind, "step": data["step"]} if data.get("step") in NOTES_STEPS else None
    if kind == "done":
        if not all(_count(data.get(key)) for key in NOTES_COUNTS):
            return None
        return {"type": kind, **{key: data[key] for key in NOTES_COUNTS}}
    return parse_event(line)


def parse_import_event(line):
    """The event an import child line holds, or None when it is not a well-formed protocol line."""
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "progress" and _number(data.get("done")) and _number(data.get("total")):
        return {"type": kind, "done": data["done"], "total": data["total"]}
    if kind == "done" and is_single_component(data.get("folder")):
        return {"type": kind, "folder": data["folder"]}
    if kind == "cancelled":
        return {"type": kind}
    file = data.get("file")
    if kind == "error" and isinstance(data.get("kind"), str) and (
            file is None or (isinstance(file, int) and not isinstance(file, bool) and file >= 0)):
        return _with_trace({"type": kind, "kind": data["kind"], "file": file}, data)
    return None


class ProcessRunner:
    """One child per `start`; `poll` hands back the new events and whether the child is finished.

    `parse` turns each child line into an event (or None to drop it); the default reads the processing protocol.
    """

    def __init__(self, prefix=CHILD, popen=subprocess.Popen, parse=parse_event):
        self._prefix = tuple(prefix)
        self._popen = popen
        self._parse = parse
        self._proc = None
        self._events = queue.Queue()
        self._eof = threading.Event()
        self._closed = False
        self._finished = False
        self.log_path = None

    def start(self, session_dir, settings_dir, relabel=False, resplit=None, notes=None):
        """Run the processing child, or with `notes` (a model class) the notes child."""
        if sum((relabel, resplit is not None, notes is not None)) > 1:
            raise ValueError("a run is one of a relabel, a re-split or notes")
        mode = ["--relabel"] if relabel else [] if resplit is None else ["--resplit", str(resplit)]
        if notes is not None:
            self._prefix, self._parse, mode = NOTES_CHILD, parse_notes_event, ["--model", notes]
        work = Path(session_dir) / "work"
        try:
            work.mkdir(exist_ok=True)
            log_path = processing_log_path(Path(session_dir))
        except OSError:
            log_path = None
        self.start_args([str(session_dir), str(settings_dir), *mode], log_path=log_path)

    def start_args(self, args, log_path=None):
        """Start the child with exactly these arguments after the prefix.

        With a `log_path` that can be opened, the child's stderr goes into that capped log; otherwise it is discarded.
        """
        extra = {}
        if sys.platform == "win32":
            extra["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", CREATE_NO_WINDOW)
        log = open_log(log_path, self._header()) if log_path is not None else None
        self.log_path = log_path if log is not None else None
        try:
            self._proc = self._popen(
                [*self._prefix, *args], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL if log is None else subprocess.PIPE,
                cwd=project_root(), text=True, encoding="utf-8", errors="replace", **extra)
        except Exception:
            if log is not None:
                log.close()
            raise
        threading.Thread(target=self._read, args=(self._proc.stdout,), daemon=True).start()
        if log is not None:
            threading.Thread(target=self._drain, args=(self._proc.stderr, log), daemon=True).start()

    def _header(self):
        module = " ".join(str(self._prefix[-1]).split())[:80] if self._prefix else ""
        return f"== {module} started {time.strftime('%Y-%m-%d %H:%M:%S')} =="

    @staticmethod
    def _drain(stderr, log):
        """Copy the child's stderr into the log until the pipe ends; only this thread ever closes the pipe."""
        try:
            for line in stderr_lines(stderr):
                log.write_line(line)
        finally:
            log.close()
            with contextlib.suppress(OSError, ValueError):
                stderr.close()

    def _read(self, stdout):
        try:
            for line in stdout:
                event = self._parse(line)
                if event is not None:
                    self._events.put(event)
        except (OSError, ValueError):
            pass
        finally:
            self._eof.set()

    def poll(self):
        """(new events in order, finished): finished once stdout has ended, the child has exited and every event was returned."""
        ended = self._eof.is_set()
        events = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                break
        finished = ended and self._proc is not None and self._proc.poll() is not None
        self._finished = self._finished or finished
        if finished and not self._closed:
            self._closed = True
            for pipe in (self._proc.stdin, self._proc.stdout):
                with contextlib.suppress(OSError, ValueError):
                    pipe.close()
        return events, finished

    def exit_code(self):
        """The child's exit code once `poll` has reported it finished, else None."""
        return self._proc.poll() if self._finished else None

    def cancel(self):
        """Ask the child to stop at its next checkpoint."""
        with contextlib.suppress(OSError, ValueError):
            self._proc.stdin.write("cancel\n")
            self._proc.stdin.flush()

    def kill(self):
        with contextlib.suppress(OSError):
            self._proc.kill()
