"""All behaviour of the transcript viewer, with no Qt: the view calls these methods and renders `state`."""
import json
from dataclasses import dataclass

from app.messages import MESSAGES
from app.session_clips import CLIPS_DIR, audio_deleted, is_cut, is_number, load_manifest, read_clip, write_clip_file
from core.handoff import fmt_ts

CLIP_SECONDS = 20.0
CLIP_LEAD_SECONDS = 1.0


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


def _valid_row(row):
    return (isinstance(row, dict) and is_number(row.get("start")) and isinstance(row.get("speaker"), str)
            and isinstance(row.get("text"), str))


def _load_rows(session_dir):
    try:
        rows = json.loads((session_dir / "transcript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ViewerUnavailable("viewer_unreadable") from e
    if not isinstance(rows, list) or not all(_valid_row(r) for r in rows):
        raise ViewerUnavailable("viewer_unreadable")
    return rows


class TranscriptViewModel:
    """`play_clip(path)` returns success; `read_range(path, first, count)` decodes some frames of a file;
    `write_clip(path, samples)` saves a WAV."""

    def __init__(self, session_dir, *, play_clip, read_range, write_clip):
        self._session = session_dir
        self._play_clip = play_clip
        self._read_range = read_range
        self._write_clip = write_clip
        rows = _load_rows(session_dir)
        self._manifest = load_manifest(session_dir)
        self._deleted = audio_deleted(session_dir)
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
        if not is_cut(path) and not self._cut(path, start):
            return
        try:
            played = self._play_clip(path)
        except OSError:
            played = False
        if not played:
            self._notice = MESSAGES["viewer_play_failed"]

    def _cut(self, path, start):
        """Write the clip at `path`; False (with the reason in the notice) when it could not be made."""
        samples = read_clip(self._session, self._manifest, start, CLIP_SECONDS, self._read_range)
        if samples is None:
            self._notice = MESSAGES["viewer_audio_missing"]
            return False
        if not write_clip_file(path, samples, self._write_clip):
            self._notice = MESSAGES["viewer_clip_failed"].format(folder=str(path.parent))
            return False
        return True
