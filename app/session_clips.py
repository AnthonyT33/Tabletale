"""Cutting short clips out of a session's recording and keeping them in its clips folder, with no Qt."""
import json
import math
import os

from core.session import TRACKS
from core.timeline import clip_at

CLIPS_DIR = "clips"


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_entry(entry):
    return (isinstance(entry, dict) and isinstance(entry.get("file"), str) and is_number(entry.get("start"))
            and is_number(entry.get("duration")))


def load_manifest(session_dir):
    """The session manifest, or None when it cannot be used to cut audio."""
    try:
        manifest = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    chunks = manifest.get("chunks") if isinstance(manifest, dict) else None
    if not isinstance(chunks, dict):
        return None
    for track in TRACKS:
        entries = chunks.get(track)
        if not isinstance(entries, list) or not all(_valid_entry(e) for e in entries):
            return None
    return manifest


def audio_deleted(session_dir):
    try:
        manifest = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(manifest, dict) and manifest.get("raw_audio") == "deleted"


def is_cut(path):
    return path.is_file() and not path.is_symlink()


def read_clip(session_dir, manifest, start, seconds, read_range, tracks=TRACKS):
    """The window's samples, or None when none of its audio could be read."""
    return clip_at(manifest, start, seconds,
                   lambda e, first, count: read_range(session_dir / e["file"], first, count), tracks=tracks)


def write_clip_file(path, samples, write_clip):
    """Write through a `.part.wav` so `path` is never half-written; False when it could not be made."""
    part = path.with_suffix(".part.wav")
    try:
        path.parent.mkdir(exist_ok=True)
        part.unlink(missing_ok=True)
        write_clip(part, samples)
        os.replace(part, path)
    except (OSError, RuntimeError):
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True
