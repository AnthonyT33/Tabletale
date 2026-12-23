"""App settings kept in one small JSON file in a caller-supplied folder."""
import copy
import json
import re
from pathlib import Path

from core.fileio import atomic_write_json
from core.hardware import TIERS

SETTINGS_FILE = "settings.json"
DEFAULTS = {"live_transcript": None, "wizard_done": [],
            "live_tier": None, "final_tier": None, "data_root": None,
            "mic_device": "", "speaker_device": "", "assistant": None,
            "update_skipped": None, "done_chime": False, "auto_process": False,
            "startup_update_check": True}
LIVE_DEFAULT_WITH_GPU = True
PLAIN_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def _valid(key, value):
    if key == "wizard_done":
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if key in ("live_tier", "final_tier"):
        return value is None or (isinstance(value, str) and value in TIERS)
    if key in ("mic_device", "speaker_device"):
        return isinstance(value, str)
    if key == "assistant":
        return value is None or (isinstance(value, str) and value != "")
    if key == "update_skipped":
        return value is None or (isinstance(value, str) and PLAIN_VERSION.fullmatch(value) is not None)
    if key == "data_root":
        return value is None or (isinstance(value, str) and value != ""
                                 and Path(value).is_absolute())
    return value is None or isinstance(value, bool)


def _read_object(settings_dir):
    try:
        with open(Path(settings_dir) / SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_settings(settings_dir):
    """The known settings; anything missing, unreadable or of the wrong type is a default."""
    raw = _read_object(settings_dir)
    return {key: copy.deepcopy(raw[key] if key in raw and _valid(key, raw[key]) else default)
            for key, default in DEFAULTS.items()}


def update_settings(settings_dir, **changes):
    """Validate and merge `changes` into the file, keeping keys this version does not know."""
    for key, value in changes.items():
        if key not in DEFAULTS:
            raise ValueError(f"unknown setting {key!r}")
        if not _valid(key, value):
            raise ValueError(f"invalid value for {key!r}: {value!r}")
    data = _read_object(settings_dir)
    data.update(changes)
    folder = Path(settings_dir)
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write_json(folder / SETTINGS_FILE, data)
    return load_settings(settings_dir)


def live_transcript_enabled(settings, gpu_present):
    """An explicit choice wins; otherwise live transcription defaults on only with a GPU."""
    explicit = settings["live_transcript"]
    if explicit is not None:
        return explicit
    return LIVE_DEFAULT_WITH_GPU if gpu_present else False
