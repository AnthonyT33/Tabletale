"""The one checked way to name and write a file inside a campaign's `memory/` folder."""
import os
import re
from pathlib import Path

from core.fileio import atomic_write_text

MEMORY_FOLDER = "memory"
MAX_PART = 100
_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)*")
_DEVICES = frozenset({"con", "prn", "aux", "nul",
                      *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))})
_REFUSED = "That name or location is not allowed in the campaign memory folder."


class MemoryPathError(ValueError):
    """A name or location that could leave `memory/` or write through a link; the message never echoes it."""

    def __init__(self):
        super().__init__(_REFUSED)


def _check_part(part):
    if not isinstance(part, str) or len(part) > MAX_PART or not _PART.fullmatch(part):
        raise MemoryPathError()
    if part.split(".", 1)[0].casefold() in _DEVICES:
        raise MemoryPathError()


def memory_path(campaign_dir, *parts):
    """`<campaign>/memory/<parts>` as a resolved path; refuses odd names and any link from `memory/` down."""
    if not parts:
        raise MemoryPathError()
    for part in parts:
        _check_part(part)
    return _unlinked(campaign_dir, parts)


def _unlinked(campaign_dir, parts):
    try:
        expected = Path(campaign_dir).resolve().joinpath(MEMORY_FOLDER, *parts)
        actual = expected.resolve()
    except (OSError, RuntimeError, ValueError) as e:
        raise MemoryPathError() from e
    if os.path.normcase(str(actual)) != os.path.normcase(str(expected)):
        raise MemoryPathError()
    return expected


def _listed(folder, name):
    try:
        return name in os.listdir(folder)
    except OSError:
        return False


def check_memory_file(campaign_dir, parts):
    """The path of a file under `memory/` that may be written or removed; refuses anything else.

    Each part must be a plain name, or exactly that of something already there (an imported session's log can
    have spaces). The file, its temporary file and every folder on the way must not be links.
    """
    if not parts:
        raise MemoryPathError()
    folder = Path(campaign_dir) / MEMORY_FOLDER
    for part in parts:
        if not _listed(folder, part):
            _check_part(part)
        folder = folder / part
    path = _unlinked(campaign_dir, parts)
    _unlinked(campaign_dir, (*parts[:-1], parts[-1] + ".tmp"))
    if not path.parent.is_dir():
        raise MemoryPathError()
    return path


def write_memory_file(campaign_dir, parts, text):
    """Atomically write `memory/<parts>`; never creates a folder."""
    path = check_memory_file(campaign_dir, parts)
    atomic_write_text(path, text)
    return path


def remove_memory_file(campaign_dir, parts):
    """Remove `memory/<parts>`."""
    check_memory_file(campaign_dir, parts).unlink()


def write_memory_text(campaign_dir, name, text):
    """Atomically write one file directly in an existing `memory/`; the temp file's path is checked too."""
    path = memory_path(campaign_dir, name)
    memory_path(campaign_dir, name + ".tmp")
    if not path.parent.is_dir():
        raise MemoryPathError()
    atomic_write_text(path, text)
    return path
