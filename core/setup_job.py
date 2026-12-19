"""The first-run setup as a background job: runs the setup steps, keeps the window's state and lines, writes a log."""
import os
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass

from core.ai_runner import default_guard
from core.bootstrap import finish_setup, setup_steps
from core.install import CREATE_NO_WINDOW, failure_kind

DETAIL_LINES = 500
LINE_CHARS = 1000
LOG_MAX_BYTES = 1_048_576
KILL_WAIT_S = 5
PHASES = ("running", "stopping", "failed", "cancelled", "done")
STEP_COUNT = 3

TEXT = {
    "title_first": "Setting up Tabletale",
    "title_refresh": "Getting Tabletale ready",
    "intro_first": ("The first start downloads the speech software (up to about 3 GB). It needs an "
                    "internet connection and can take a while. Tabletale opens by itself when setup "
                    "is done."),
    "intro_refresh": ("Some speech software needs to be downloaded or updated. This can take a while. "
                      "Tabletale opens by itself when it is done."),
    "step_prepare": "Preparing setup",
    "step_tool": "Getting the download tool ready",
    "step_packages_first": "Downloading speech software (up to about 3 GB)",
    "step_packages_refresh": "Downloading and updating speech software",
    "step_count": "Step {n} of 3",
    "stopping": "Stopping setup...",
    "done": "Setup is done. Opening Tabletale...",
    "failed_offline": "Setup stopped: no internet. Check your connection, then press Try\u00a0again.",
    "failed_disk": ("Setup stopped because the disk is full. Free up about 8 GB, then press "
                    "Try\u00a0again."),
    "failed_other": ("Setup stopped unexpectedly. Press Try\u00a0again. If it keeps failing, restart "
                     "your PC first."),
    "log_saved": "Details were saved to {path}",
    "details_show": "Show details",
    "details_hide": "Hide details",
    "button_cancel": "Cancel",
    "button_retry": "Try again",
    "button_close": "Close",
    "confirm_title": "Stop setup?",
    "confirm_body": ("Stop setup now? Tabletale is not ready yet. It will set up again the next time "
                     "you open it."),
}
FAILURE_TEXT = {"install_offline": "failed_offline", "install_disk": "failed_disk",
                "install_failed": "failed_other"}


@dataclass(frozen=True)
class SetupState:
    phase: str
    step: int
    title: str
    intro: str
    status: str
    step_label: str
    message: str
    log_path: str | None


CREATE_SUSPENDED = 0x00000004


def popen_step(step):
    """Start one setup step with its output merged into one pipe and no console window.

    On Windows the process starts suspended so it can be put in its process-tree guard before it runs
    and spawns children; resume_step lets it go.
    """
    return subprocess.Popen(
        step.argv, cwd=step.cwd, env=step.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", close_fds=True,
        creationflags=(CREATE_NO_WINDOW | CREATE_SUSPENDED) if sys.platform == "win32" else 0)


def resume_step(proc):
    """Let a step started by popen_step run; does nothing off Windows."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.restype = ctypes.c_long
    status = ntdll.NtResumeProcess(int(proc._handle))
    if status != 0:
        raise OSError(f"could not start the setup step (status {status & 0xFFFFFFFF:#x})")


class _Log:
    """The size-capped setup log; a write that fails is ignored and never changes the outcome."""

    def __init__(self, path):
        self.path = None
        self._file = None
        self._bytes = 0
        self._capped = False
        try:
            self._file = open(path, "w", encoding="utf-8", newline="\n")
            self.path = str(path)
        except OSError:
            pass

    def write(self, text):
        if self._file is None:
            return
        try:
            self._file.write(text + "\n")
            self._file.flush()
        except (OSError, ValueError):
            pass

    def output(self, text):
        if self._capped:
            return
        size = len(text.encode("utf-8", "replace")) + 1
        if self._bytes + size > LOG_MAX_BYTES:
            self._capped = True
            self.write("== Note: the rest of the output is not saved here, the log is full")
            return
        self._bytes += size
        self.write(text)

    def close(self):
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass


class _Held:
    """A running step and its process-tree guard; stopping it ends the whole tree."""

    def __init__(self, proc, guard):
        self._proc = proc
        self._guard = guard
        self._stopped = False
        self._lock = threading.Lock()

    def stop(self):
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            if self._guard is not None:
                self._close_guard()
            else:
                self._proc.kill()

    def release(self):
        with self._lock:
            self._close_guard()

    def _close_guard(self):
        guard, self._guard = self._guard, None
        if guard is not None:
            guard.close()


class SetupJob:
    """Runs the setup steps on a worker thread; the window reads it only through drain(), cancel() and retry()."""

    def __init__(self, lay, mode, *, spawn=popen_step, guard=default_guard, resume=resume_step,
                 environ=os.environ):
        self._lay = lay
        self._mode = mode
        self._spawn = spawn
        self._guard = guard
        self._resume = resume
        self._steps = setup_steps(lay, environ)
        self._lock = threading.Lock()
        self._lines = deque(maxlen=DETAIL_LINES)
        self._thread = None
        self._reset()

    def _reset(self):
        self._phase = "running"
        self._step = 1
        self._status = self._status_text(self._steps[0])
        self._message = ""
        self._log_path = None
        self._cancel_requested = False
        self._committed = False
        self._held = None
        self._lines.clear()

    def _status_text(self, step):
        return TEXT["step_packages_" + self._mode] if step.key == "packages" else TEXT["step_" + step.key]

    def start(self):
        with self._lock:
            if self._thread is not None:
                return
            self._launch()

    def _launch(self):
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def drain(self):
        """The current state and the lines that arrived since the last call; never waits on the worker."""
        with self._lock:
            lines = tuple(self._lines)
            self._lines.clear()
            phase = self._phase
            status = {"stopping": TEXT["stopping"], "done": TEXT["done"]}.get(phase, self._status)
            state = SetupState(
                phase=phase, step=self._step, title=TEXT["title_" + self._mode],
                intro=TEXT["intro_" + self._mode], status=status,
                step_label=TEXT["step_count"].format(n=self._step), message=self._message,
                log_path=self._log_path)
        return state, lines

    def cancel(self):
        """Ask the running step to stop; False when there is nothing left to stop or setup has committed."""
        with self._lock:
            if self._phase != "running" or self._committed:
                return False
            self._phase = "stopping"
            self._cancel_requested = True
            held = self._held
        if held is not None:
            held.stop()
        return True

    def retry(self):
        """Run again from the first step after a failure; False in any other phase."""
        with self._lock:
            if self._phase != "failed":
                return False
            self._reset()
            self._launch()
        return True

    def _post(self, line):
        with self._lock:
            self._lines.append(line)

    def _cancelled(self):
        with self._lock:
            return self._cancel_requested

    def _work(self):
        log = _Log(self._lay.setup_log)
        with self._lock:
            self._log_path = log.path
        kind = None
        try:
            phase, kind = self._run_steps(log)
        except OSError as exc:
            log.write(f"== Note: {exc}")
            phase, kind = "failed", failure_kind(str(exc))
        except Exception as exc:
            log.write(f"== Note: {type(exc).__name__}: {exc}")
            phase, kind = "failed", "install_failed"
        if phase == "failed" and self._cancelled():
            phase, kind = "cancelled", None
        log.write("== Result: " + {"done": "done", "cancelled": "cancelled"}.get(phase, f"failed ({kind})"))
        log.close()
        with self._lock:
            self._message = TEXT[FAILURE_TEXT[kind]] if phase == "failed" else ""
            self._phase = phase

    def _run_steps(self, log):
        for number, step in enumerate(self._steps, start=1):
            if self._cancelled():
                return "cancelled", None
            code, kept = self._run_step(number, step, log)
            if self._cancelled():
                return "cancelled", None
            if code != 0:
                return "failed", failure_kind("\n".join(kept))
        with self._lock:
            if self._cancel_requested:
                return "cancelled", None
            self._committed = True
        self._lay.marker.parent.mkdir(parents=True, exist_ok=True)
        finish_setup(self._lay)
        return "done", None

    def _run_step(self, number, step, log):
        status = self._status_text(step)
        with self._lock:
            self._step = number
            self._status = status
            self._lines.append(TEXT["step_count"].format(n=number) + ": " + status)
        log.write(f"== Step {number} of {STEP_COUNT}: " + " ".join(str(part) for part in step.argv))
        proc = self._spawn(step)
        held = None
        try:
            held = self._hold(proc, log)
            self._resume(proc)
        except BaseException:
            proc.kill()
            if held is not None:
                held.release()
                with self._lock:
                    self._held = None
            raise
        kept = deque(maxlen=DETAIL_LINES)
        try:
            self._read(proc, kept, log)
            try:
                code = proc.wait(KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                code = None
        finally:
            held.release()
            with self._lock:
                self._held = None
        return code, kept

    def _hold(self, proc, log):
        try:
            guard = self._guard(proc)
        except OSError as exc:
            guard = None
            log.write(f"== Note: could not group this step's programs ({exc}); "
                      "Cancel will stop only the main one")
        held = _Held(proc, guard)
        with self._lock:
            self._held = held
            stop_now = self._cancel_requested
        if stop_now:
            held.stop()
        return held

    def _read(self, proc, kept, log):
        while True:
            try:
                raw = proc.stdout.readline(LINE_CHARS)
            except (OSError, ValueError):
                return
            if not raw:
                break
            line = raw.removesuffix("\n").removesuffix("\r")
            self._post(line)
            log.output(line)
            kept.append(line)
        try:
            proc.stdout.close()
        except OSError:
            pass
