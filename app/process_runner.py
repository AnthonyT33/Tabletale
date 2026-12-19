"""Runs the processing child and turns its stdout lines into validated events; no Qt."""
import contextlib
import json
import math
import queue
import subprocess
import sys
import threading

from app.paths import project_root
from core.processing import STEPS
from core.session import is_single_component

CHILD = (sys.executable, "-m", "app.process_job")
IMPORT_CHILD = (sys.executable, "-m", "app.import_job")
CREATE_NO_WINDOW = 0x08000000
STAGE_NAMES = ("mic", "game", "speakers", "render")
STATUSES = ("started", "cached", "done")
VOICES_KEYS = ("found", "min", "max", "notes")


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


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
        return {"type": kind, "kind": data["kind"]}
    return None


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
        return {"type": kind, "kind": data["kind"], "file": file}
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

    def start(self, session_dir, settings_dir, relabel=False, resplit=None):
        if relabel and resplit is not None:
            raise ValueError("a run is either a relabel or a re-split")
        mode = ["--relabel"] if relabel else [] if resplit is None else ["--resplit", str(resplit)]
        self.start_args([str(session_dir), str(settings_dir), *mode])

    def start_args(self, args):
        """Start the child with exactly these arguments after the prefix."""
        extra = {}
        if sys.platform == "win32":
            extra["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", CREATE_NO_WINDOW)
        self._proc = self._popen(
            [*self._prefix, *args], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=project_root(), text=True,
            encoding="utf-8", errors="replace", **extra)
        threading.Thread(target=self._read, args=(self._proc.stdout,), daemon=True).start()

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
        if finished and not self._closed:
            self._closed = True
            for pipe in (self._proc.stdin, self._proc.stdout):
                with contextlib.suppress(OSError, ValueError):
                    pipe.close()
        return events, finished

    def cancel(self):
        """Ask the child to stop at its next checkpoint."""
        with contextlib.suppress(OSError, ValueError):
            self._proc.stdin.write("cancel\n")
            self._proc.stdin.flush()

    def kill(self):
        with contextlib.suppress(OSError):
            self._proc.kill()
