"""The naming screen's microphone card: the name the mic lines carry and clips of the mic track, with no Qt."""
import json

from app.messages import MESSAGES
from app.naming_names import typed_entry, use_name
from app.session_clips import CLIPS_DIR, audio_deleted, is_cut, is_number, load_manifest, read_clip, write_clip_file
from core.campaign import overlay_campaign
from core.config import read_config
from core.handoff import MIC
from core.mic_person import mic_person, read_mic_person, save_mic_person, usable_name
from core.voice_clips import pick_clips


class ClipNotCut(Exception):
    """A mic clip has no file yet and could not be cut from the recording."""


class NoMic:
    """Stands in on a screen without a microphone card."""
    clips = ()

    def check(self):
        raise ValueError("there is no microphone card")

    def join(self, names):
        pass

    def card(self, make_state, names, play_fields):
        return None

    def unsaved(self):
        return False

    def save(self):
        pass


class MicTrack:
    """`name` is what the box shows, "" while there is no usable one. `clips` are the playable
    `(path, start, seconds)` windows: without a recording to cut from, only those already cut."""

    def __init__(self, session_dir, name, seconds, windows, *, read_range, write_clip):
        self._session = session_dir
        self.name = self._opened = self._effective = name
        self._stored = read_mic_person(session_dir) is not None
        self.minutes = seconds / 60
        self._manifest = None if audio_deleted(session_dir) else load_manifest(session_dir)
        self._read_range = read_range
        self._write_clip = write_clip
        self.clips = [c for c in windows if self._manifest is not None or is_cut(c[0])]

    def check(self):
        """Nothing to refuse: there is a card."""

    def join(self, names):
        """List the name in `names`, taking the listed spelling so an untouched card is not a change."""
        if self.name:
            self.name = self._opened = self._effective = use_name(names, self.name)

    def type_name(self, names, text):
        """Accept typed text; returns the notice to show, "" when there is none."""
        action, value = typed_entry(text, names, new_index=-1)
        if action == "pick":
            self.name = names[value]
        elif action == "name":
            self.name = use_name(names, value)
        return MESSAGES["naming_bad_name"] if action == "bad" else ""

    def _source(self):
        if self._stored or self.name != self._opened:
            return MESSAGES["naming_mic_set"]
        return MESSAGES["naming_mic_from_settings" if self.name else "naming_unnamed"]

    def card(self, make_state, names, play_fields):
        return make_state(
            title=MESSAGES["naming_mic_title"], talk=MESSAGES["naming_talk"].format(minutes=f"{self.minutes:.1f}"),
            match=self._source(), options=list(names), selected=names.index(self.name) if self.name else -1,
            hint=MESSAGES["naming_mic_note"], **play_fields)

    def unsaved(self):
        return self.name != self._opened or self.name != self._effective

    def save(self):
        """Store the name if it differs from the one in effect; raises OSError."""
        if self.name != self._effective:
            save_mic_person(self._session, self.name)
            self._effective = self.name
            self._stored = True

    def clip_file(self, clip):
        """The path of a window's clip, cutting it first if needed."""
        path, start, seconds = clip
        if is_cut(path):
            return path
        samples = None
        if self._manifest is not None:
            samples = read_clip(self._session, self._manifest, start, seconds, self._read_range, tracks=("mic",))
        if samples is None or not write_clip_file(path, samples, self._write_clip):
            raise ClipNotCut(path)
        return path


def _valid_line(row):
    return (isinstance(row, dict) and is_number(row.get("start")) and is_number(row.get("end"))
            and row["end"] >= row["start"])


def _mic_lines(session_dir):
    """The mic's transcribed lines; empty when there are none or the file can't be used."""
    try:
        rows = json.loads((session_dir / "work" / "mic_segments.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return rows if isinstance(rows, list) and all(_valid_line(r) for r in rows) else []


def _name_in_effect(session_dir, campaign_dir, app_dir):
    """The name the next render gives the mic, "" if unusable; None when the settings can't be read."""
    try:
        cfg = overlay_campaign(read_config(app_dir), campaign_dir)
    except (OSError, ValueError, TypeError):
        return None
    try:
        name = mic_person(session_dir, cfg)
    except (KeyError, TypeError):
        return ""
    return name if usable_name(name) else ""


def open_mic_track(session_dir, campaign_dir, app_dir, *, read_range, write_clip):
    """The microphone card of a session, or None without mic lines or readable settings."""
    lines = _mic_lines(session_dir)
    name = _name_in_effect(session_dir, campaign_dir, app_dir) if lines else None
    if name is None:
        return None
    windows = [(session_dir / CLIPS_DIR / f"mic_{round(s * 1000):09d}_{round((e - s) * 1000)}.wav", s, e - s)
               for s, e in pick_clips([(r["start"], r["end"], MIC) for r in lines], MIC)]
    return MicTrack(session_dir, name, sum(r["end"] - r["start"] for r in lines), windows,
                    read_range=read_range, write_clip=write_clip)
