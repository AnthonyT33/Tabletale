"""The kept last error and the report behind Copy diagnostics; no Qt.

The report is built only from values known to be safe: no exception message, log line, file path or name is read.
"""
import json
import platform
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from importlib import metadata
from pathlib import Path

from app.child_log import clean_trace, exit_code_text, failure_trace, mask_secrets
from app.paths import project_root
from core.fileio import atomic_write_json
from core.hardware import GpuInfo, gpu_status, probe_gpu
from core.install import CREATE_NO_WINDOW
from core.update_check import current_version, is_installed, parse_version

LAST_ERROR_FILE = "last-error.json"
AREAS = ("process", "resplit", "relabel", "import", "recording", "app", "wizard", "local_ai", "notes")
AT_FORMAT = "%Y-%m-%d %H:%M:%S"
PACKAGES = ("torch", "faster-whisper", "ctranslate2", "pyannote.audio", "huggingface_hub", "numpy",
            "PySide6-Essentials", "PyAudioWPatch")
_KIND = re.compile(r"[a-z][a-z0-9_]{0,59}")


def _is_kind(value):
    return isinstance(value, str) and _KIND.fullmatch(value) is not None


def _is_code(value):
    return value is None or (isinstance(value, int) and not isinstance(value, bool))


def _is_time(value):
    try:
        return datetime.strptime(value, AT_FORMAT).strftime(AT_FORMAT) == value
    except (TypeError, ValueError):
        return False


_RULES = {
    "at": _is_time,
    "version": lambda value: value is None or parse_version(value) is not None,
    "area": lambda value: value in AREAS,
    "kind": _is_kind,
    "exit_code": _is_code,
    "trace": lambda value: isinstance(value, list) and clean_trace(value) == value,
}


class LastErrorStore:
    """The most recent error only, in the settings folder and in memory."""

    def __init__(self, settings_dir, *, version=None, clock=datetime.now):
        self._path = Path(settings_dir) / LAST_ERROR_FILE
        self._version = version
        self._clock = clock
        self._latest = None

    def record(self, area, kind, exit_code=None, trace=()):
        """Keep this error; a write that fails leaves it in memory and raises nothing."""
        self._latest = {
            "at": self._clock().strftime(AT_FORMAT), "version": self._version, "area": area,
            "kind": kind if _is_kind(kind) else "unknown", "exit_code": exit_code if _is_code(exit_code) else None,
            "trace": clean_trace(list(trace)),
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(self._path, self._latest)
        except OSError:
            pass  # a full disk is itself a likely last error; `last` still has it until the app closes

    def last(self):
        """The last error's fields, or None; a file that breaks any rule counts as none."""
        if self._latest is not None:
            return dict(self._latest)
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        if not isinstance(data, dict) or not all(key in data and ok(data[key]) for key, ok in _RULES.items()):
            return None
        return {key: data[key] for key in _RULES}


@dataclass(frozen=True)
class Facts:
    app_version: str
    installed: bool
    system: str
    python: str
    gpu: GpuInfo
    packages: dict


def _package_version(name):
    """Read from the installed metadata: importing the model packages would freeze and bloat the window."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def collect_facts(run=subprocess.run):
    """This PC's facts; `run` starts the GPU probe, which can take seconds."""
    if sys.platform == "win32":
        run = partial(run, creationflags=CREATE_NO_WINDOW)
    app_dir = project_root()
    return Facts(app_version=current_version(app_dir), installed=is_installed(app_dir, sys.platform),
                 system=platform.platform(), python=platform.python_version(), gpu=probe_gpu(run=run),
                 packages={name: _package_version(name) for name in PACKAGES})


def _gpu_line(gpu):
    if gpu is None:
        return "GPU: no NVIDIA GPU found"
    major, minor = gpu.compute_capability
    return f"GPU: {gpu.name}, compute {major}.{minor}, {gpu.vram_mb} MB ({gpu_status(gpu)})"


def _error_lines(last):
    if last is None:
        return ["Last error: none recorded"]
    lines = [f"Last error: {last['area']}, {last['kind']}", f"When: {last['at']}",
             f"App version then: {last['version'] or 'unknown'}"]
    if last["exit_code"] is not None:
        lines.append(f"Exit code: {exit_code_text(last['exit_code'])}")
    return lines + (["Trace:", *last["trace"]] if last["trace"] else ["Trace: none"])


def report_text(facts, last):
    """The plain-text report; `last` is what `LastErrorStore.last` returned."""
    lines = ["Tabletale diagnostics",
             f"App: {facts.app_version or 'unknown'} ({'installed' if facts.installed else 'source'})",
             f"System: {facts.system}", f"Python: {facts.python}", _gpu_line(facts.gpu),
             *(f"{name}: {facts.packages.get(name) or 'not installed'}" for name in PACKAGES),
             "", *_error_lines(last)]
    return mask_secrets("\n".join(lines))


def install_excepthook(on_error):
    """Report an unhandled exception to `on_error`, then call the hook that was there before.

    A crash with the same trace as the one just reported is not reported again, so a fault in a timer tick
    does not write the disk on every tick.
    """
    previous = sys.excepthook
    reported = None

    def hook(kind, value, tb):
        nonlocal reported
        try:
            if isinstance(value, Exception):
                trace = failure_trace(value)
                if trace != reported:
                    reported = trace
                    on_error("app", "crash", trace=trace)
        finally:
            previous(kind, value, tb)

    sys.excepthook = hook
