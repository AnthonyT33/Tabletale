"""Moving a pre-rename install (data and settings folders) to the current product name."""
import os
from pathlib import Path, PureWindowsPath

LEGACY_NAME = "DnD Transcriber"


def move_legacy_folder(old, new, rename=os.rename):
    """The folder to use: `old` is renamed to `new` once, never copied, merged or deleted.

    Returns `new` when there is nothing to move, and `old` when `new` already exists or the rename fails.
    """
    old, new = Path(old), Path(new)
    if not old.is_dir():
        return new
    if new.exists():
        return old
    try:
        rename(old, new)
    except OSError:
        return old
    return new


def is_legacy_default(saved, default):
    """Whether `saved` is the pre-rename default: `default`'s parent plus the legacy name.

    Windows path rules apply on any host: whole path, case-insensitive, either separator.
    """
    legacy = PureWindowsPath(str(default)).parent / LEGACY_NAME
    return _folded(saved) == _folded(legacy)


def _folded(path):
    return tuple(part.casefold() for part in PureWindowsPath(str(path)).parts)
