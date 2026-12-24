"""A dated copy of the campaign memory, made before something rewrites it."""
import os
import shutil
import uuid
from pathlib import Path

from core.memory_paths import MEMORY_FOLDER

BACKUPS_FOLDER = "memory_backups"


def back_up_memory(campaign_dir, session_name, now):
    """Copy `memory/` to a new folder under `memory_backups/` and return it; None when there is no memory yet.

    The copy is renamed into place, so a folder with its final name is always complete. Raises OSError.
    """
    memory = Path(campaign_dir) / MEMORY_FOLDER
    if not memory.is_dir():
        return None
    backups = Path(campaign_dir) / BACKUPS_FOLDER
    backups.mkdir(exist_ok=True)
    name = f"{now:%Y-%m-%d_%H%M%S}-{session_name}"
    target, number = backups / name, 1
    while target.exists():
        number += 1
        target = backups / f"{name}-{number}"
    partial = backups / f".partial-{uuid.uuid4().hex}"
    try:
        shutil.copytree(memory, partial)
        os.rename(partial, target)
    except OSError:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return target
