"""Session manifest: which chunk files exist and where they sit on the session timeline."""
import datetime
import json
import threading
import time
from pathlib import Path

from core.fileio import atomic_write_json, atomic_write_text

TARGET_SR = 16000  # Whisper and pyannote both work at 16 kHz mono
MANIFEST = "manifest.json"
SESSIONS_DIR = "sessions"
NOTES_FILE = "session_notes.md"
TRACKS = ("mic", "table")


def is_single_component(name):
    """True when `name` is one path component: not empty, `.` or `..`, and free of `/`, `\\` and NUL."""
    return (isinstance(name, str) and name not in ("", ".", "..")
            and not any(c in name for c in "/\\\0"))


def new_session_folder(campaign_dir, stem):
    """Create and return `<campaign>/sessions/<stem>`, or `<stem>_2`, `<stem>_3`... when that name is taken."""
    if not is_single_component(stem):
        raise ValueError(f"{stem!r} cannot be used as a session folder name")
    sessions = Path(campaign_dir) / SESSIONS_DIR
    sessions.mkdir(parents=True, exist_ok=True)
    suffix = 1
    while True:
        folder = sessions / (stem if suffix == 1 else f"{stem}_{suffix}")
        try:
            folder.mkdir()
        except FileExistsError:
            suffix += 1
            continue
        return folder


class Manifest:
    """Session index: which chunk files exist and where they sit on the session timeline."""

    def __init__(self, session_dir, chunk_seconds):
        self.path = session_dir / MANIFEST
        self.lock = threading.Lock()
        if self.path.exists():
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        else:
            self.data = {
                "session_start_epoch": time.time(),
                "chunk_seconds": chunk_seconds,
                "sample_rate": TARGET_SR,
                "runs": [],
                "chunks": {t: [] for t in TRACKS},
            }
            self.save()

    def next_index(self):
        return max((c["index"] for t in TRACKS for c in self.data["chunks"][t]), default=-1) + 1

    def start_run(self, offset, started_epoch=None):
        with self.lock:
            run = {"start_offset": round(offset, 3), "started": datetime.datetime.now().isoformat(timespec="seconds")}
            if started_epoch is not None:
                run["started_epoch"] = started_epoch
            self.data["runs"].append(run)
            self.data["ended"] = False
            self.save()

    def pause(self, at):
        """Mark the last run as paused at timeline second `at`; the session stays unended."""
        with self.lock:
            self.data["runs"][-1]["paused_at"] = round(at, 3)
            self.save()

    def truncate_runs(self, count):
        """Drop runs beyond the first `count`, undoing a run that never got going."""
        with self.lock:
            del self.data["runs"][count:]
            self.save()

    def end(self):
        """Mark the session as cleanly finished; call after both writers have stopped."""
        with self.lock:
            self.data["ended"] = True
            self.save()

    def add_chunk(self, track, entry):
        with self.lock:
            self.data["chunks"][track].append(entry)
            self.save()

    def save(self):
        atomic_write_json(self.path, self.data)


def mark_ended(session_dir):
    """Set `ended` in an existing manifest and keep every other key; never creates a manifest."""
    path = session_dir / MANIFEST
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a session manifest")
    data["ended"] = True
    atomic_write_json(path, data)


def _epoch_and_ended(session_dir):
    """(session_start_epoch, ended) from a session's manifest, or None if it is unusable."""
    try:
        with open(session_dir / MANIFEST, encoding="utf-8") as f:
            data = json.load(f)
        epoch = data["session_start_epoch"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if isinstance(epoch, bool) or not isinstance(epoch, (int, float)):
        return None
    return epoch, data.get("ended") is True


def start_epoch(session_dir):
    """The session's `session_start_epoch`, or None when its manifest doesn't give one."""
    info = _epoch_and_ended(session_dir)
    return None if info is None else info[0]


def find_unended_session(campaign_dir):
    """The campaign's latest session folder if it did not end cleanly, else None."""
    sessions = Path(campaign_dir) / SESSIONS_DIR
    try:
        folders = [p for p in sessions.iterdir() if p.is_dir()]
    except OSError:
        return None
    found = []
    for folder in folders:
        info = _epoch_and_ended(folder)
        if info is not None:
            found.append((info[0], folder.name, info[1], folder))
    if not found:
        return None
    _, _, ended, folder = max(found, key=lambda item: item[:2])
    return None if ended else folder


def _status(folder, ended):
    if not ended:
        return "unended"
    if (folder / "for_ai.md").is_file():
        return "done"
    if any((folder / "work" / name).exists()
           for name in ("mic_segments.json", "table_words.json", "diarization.json")):
        return "partial"
    return "new"


def list_sessions(campaign_dir):
    """[(folder, status)] for the campaign's usable sessions, newest first; status is unended, done, partial or new."""
    try:
        folders = [p for p in (Path(campaign_dir) / SESSIONS_DIR).iterdir() if p.is_dir()]
    except OSError:
        return []
    found = []
    for folder in folders:
        info = _epoch_and_ended(folder)
        if info is not None:
            found.append((info[0], folder.name, folder, _status(folder, info[1])))
    found.sort(key=lambda item: item[:2], reverse=True)
    return [(folder, status) for _, _, folder, status in found]


def read_notes(session_dir):
    """The session's notes text, or an empty string if none were saved."""
    try:
        return (session_dir / NOTES_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def save_notes(session_dir, text):
    """Atomically save the notes with `\\n` newlines; the session folder must already exist."""
    atomic_write_text(session_dir / NOTES_FILE, text.replace("\r\n", "\n").replace("\r", "\n"))
