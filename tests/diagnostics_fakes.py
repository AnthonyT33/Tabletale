"""Privacy sentinels, raising helpers with known line numbers, an error spy and fixed report facts."""
import json

SPEECH = "Then the lich whispered the password"
PLAYER = "Zelphira Quill"
WINDOWS_PATH = r"C:\Users\Anna\Documents\game.flac"
TOKEN = "hf_" + "QzJk" * 8 + "Qz"
SECRET = f"{SPEECH} {PLAYER} {WINDOWS_PATH} {TOKEN}"
SENTINELS = ("lich whispered", "Zelphira", "Anna", "game.flac", TOKEN[:12])

TRACE = ["RuntimeError", "  app.process_job:44 in _process", "OSError (errno 28)", "  core.fileio:9 in save"]


def assert_clean(value):
    text = value if isinstance(value, str) else json.dumps(value)
    assert [s for s in SENTINELS if s in text] == []


class Errors:
    """An `on_error` seam that keeps every call."""

    def __init__(self):
        self.calls = []

    def __call__(self, area, kind, exit_code=None, trace=()):
        self.calls.append((area, kind, exit_code, list(trace)))


# The expected line numbers below are offsets from each function's `def` line: keep the bodies' shape.
def disk_helper():
    raise OSError(28, SECRET, SECRET)


def chaining_helper():
    try:
        disk_helper()
    except OSError as exc:
        raise RuntimeError(SECRET) from exc


class FakeWinError(OSError):
    winerror = 1450


def windows_helper():
    raise FakeWinError(28, SECRET)


def context_helper():
    try:
        windows_helper()
    except OSError:
        raise ValueError(SECRET)


def caught(fn):
    try:
        fn()
    except Exception as exc:
        return exc


def frame(fn, offset):
    return f"  {__name__}:{fn.__code__.co_firstlineno + offset} in {fn.__name__}"


def facts(**changes):
    from app.diagnostics import Facts
    from core.hardware import GpuInfo
    values = {
        "app_version": "0.1.1", "installed": True, "system": "Windows-10-10.0.19045-SP0", "python": "3.11.9",
        "gpu": GpuInfo("NVIDIA GeForce GTX 1070", (6, 1), 8192),
        "packages": {"torch": "2.7.1+cu126", "faster-whisper": "1.1.0", "ctranslate2": "4.5.0",
                     "pyannote.audio": "3.3.2", "huggingface_hub": "0.36.0", "numpy": "1.26.4",
                     "PySide6-Essentials": "6.12.1", "PyAudioWPatch": "0.2.12.7"},
    }
    values.update(changes)
    return Facts(**values)
