"""All behaviour of the transcript viewer, with no Qt: the view calls these methods and renders `state`."""
import json
import math
import os
from dataclasses import dataclass

from app.messages import MESSAGES
from core.handoff import fmt_ts
from core.session import TRACKS
from core.timeline import clip_at

CLIP_SECONDS = 20.0
CLIP_LEAD_SECONDS = 1.0
CLIPS_DIR = "clips"


class ViewerUnavailable(Exception):
    """The viewer cannot open; `kind` is the MESSAGES key that says why."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True)
class ViewerState:
    title: str = ""
    intro: str = ""
    lines: tuple = ()
    empty_text: str = ""
    query: str = ""
    matches: tuple = ()
    current_line: int = -1
    match_text: str = ""
    nav_enabled: bool = False
    notice: str = ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_row(row):
    return (isinstance(row, dict) and _number(row.get("start")) and isinstance(row.get("speaker"), str)
            and isinstance(row.get("text"), str))


def _load_rows(session_dir):
    try:
        rows = json.loads((session_dir / "transcript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ViewerUnavailable("viewer_unreadable") from e
    if not isinstance(rows, list) or not all(_valid_row(r) for r in rows):
        raise ViewerUnavailable("viewer_unreadable")
    return rows


def _valid_entry(entry):
    return (isinstance(entry, dict) and isinstance(entry.get("file"), str) and _number(entry.get("start"))
            and _number(entry.get("duration")))


def _load_manifest(session_dir):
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


def _audio_deleted(session_dir):
    try:
        manifest = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(manifest, dict) and manifest.get("raw_audio") == "deleted"


class TranscriptViewModel:
    """`play_clip(path)` returns success; `read_range(path, first, count)` decodes some frames of a file;
    `write_clip(path, samples)` saves a WAV."""

    def __init__(self, session_dir, *, play_clip, read_range, write_clip):
        self._session = session_dir
        self._play_clip = play_clip
        self._read_range = read_range
        self._write_clip = write_clip
        rows = _load_rows(session_dir)
        self._manifest = _load_manifest(session_dir)
        self._deleted = _audio_deleted(session_dir)
        self._starts = [r["start"] for r in rows]
        self._lines = tuple(MESSAGES["viewer_line"].format(time=fmt_ts(r["start"]), speaker=r["speaker"],
                                                           text=r["text"]) for r in rows)
        self._texts = [r["text"].casefold() for r in rows]
        self._query = ""
        self._matches = ()
        self._cur = 0
        self._notice = ""

    def state(self):
        matches = self._matches
        if self._query.strip() == "":
            match_text = ""
        elif not matches:
            match_text = MESSAGES["viewer_no_matches"]
        else:
            match_text = MESSAGES["viewer_match_count"].format(current=self._cur + 1, total=len(matches))
        return ViewerState(
            title=MESSAGES["viewer_title"].format(session=self._session.name), intro=MESSAGES["viewer_intro_deleted" if self._deleted else "viewer_intro"],
            lines=self._lines, empty_text="" if self._lines else MESSAGES["viewer_no_lines"],
            query=self._query, matches=matches, current_line=matches[self._cur] if matches else -1,
            match_text=match_text, nav_enabled=bool(matches), notice=self._notice)

    def set_query(self, text):
        self._notice = ""
        self._query = text
        needle = text.strip().casefold()
        self._matches = (tuple(i for i, t in enumerate(self._texts) if needle in t) if needle else ())
        self._cur = 0

    def next_match(self):
        self._step(1)

    def previous_match(self):
        self._step(-1)

    def _step(self, by):
        self._notice = ""
        if self._matches:
            self._cur = (self._cur + by) % len(self._matches)

    def play(self, i):
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(self._lines):
            raise ValueError(f"no line {i!r}")
        self._notice = ""
        if self._deleted:
            self._notice = MESSAGES["viewer_audio_deleted"]
            return
        if self._manifest is None:
            self._notice = MESSAGES["viewer_audio_missing"]
            return
        start = max(0.0, self._starts[i] - CLIP_LEAD_SECONDS)
        path = self._session / CLIPS_DIR / f"line_{round(start * 1000):09d}_{round(CLIP_SECONDS * 1000)}.wav"
        if not (path.is_file() and not path.is_symlink()) and not self._cut(path, start):
            return
        try:
            played = self._play_clip(path)
        except OSError:
            played = False
        if not played:
            self._notice = MESSAGES["viewer_play_failed"]

    def _cut(self, path, start):
        """Write the clip at `path`; False (with the reason in the notice) when it could not be made."""
        samples = clip_at(self._manifest, start, CLIP_SECONDS,
                          lambda e, first, count: self._read_range(self._session / e["file"], first, count))
        if samples is None:
            self._notice = MESSAGES["viewer_audio_missing"]
            return False
        part = path.with_suffix(".part.wav")
        try:
            path.parent.mkdir(exist_ok=True)
            part.unlink(missing_ok=True)
            self._write_clip(part, samples)
            os.replace(part, path)
        except (OSError, RuntimeError):
            self._notice = MESSAGES["viewer_clip_failed"].format(folder=str(path.parent))
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            return False
        return True
