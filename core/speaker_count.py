"""How many voices the speaker stage looks for, and what one speaker run recorded about it; no Qt."""
import json
from collections.abc import Mapping
from typing import NamedTuple

SPARE_VOICES = 1
MAX_TYPED_VOICES = 20
MAX_NOTES = 5
MAX_NOTE_CHARS = 300
NOTE_WORDS = ("speaker", "cluster")
SOURCES = ("campaign", "session", "resplit")
DOMINANT_SHARE = 0.6
MIN_SPLIT_HEADCOUNT = 3
SPLIT_EXTRA = 1


class Requested(NamedTuple):
    low: int
    high: int
    source: str
    players: "int | None" = None


class SpeakerRun(NamedTuple):
    found: "int | None"
    requested: "Requested | None"
    notes: tuple


class SplitOffer(NamedTuple):
    label: str
    percent: int
    count: int


def table_headcount(final_cfg, manifest):
    """Voices expected on the game track: the campaign's count, plus the DM on an import."""
    voices = int(final_cfg.get("num_table_speakers", 0) or 0)
    if manifest.get("source") == "import" and voices > 0:
        voices += 1
    return voices


def voice_range(headcount):
    """(min, max) for the speaker stage; (0, 0) means no bounds."""
    return (headcount, headcount + SPARE_VOICES) if headcount > 0 else (0, 0)


def parse_voice_count(text):
    """The count a user typed (1 or 2 ASCII digits, 1 to 20), or None."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if len(text) > 2 or not (text.isascii() and text.isdigit()):
        return None
    count = int(text)
    return count if 1 <= count <= MAX_TYPED_VOICES else None


def relevant_notes(messages):
    """The engine messages that are about speakers or clusters, folded, cut, de-duplicated and capped."""
    kept = []
    for message in messages:
        if not isinstance(message, str):
            continue
        text = " ".join(message.split())
        if not any(word in text.casefold() for word in NOTE_WORDS):
            continue
        if len(text) > MAX_NOTE_CHARS:
            text = text[:MAX_NOTE_CHARS] + "\u2026"
        if text not in kept:
            kept.append(text)
    return tuple(kept[:MAX_NOTES])


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _requested(data):
    low, high, source, players = (data.get(key) for key in ("min", "max", "source", "players"))
    if _count(low) and _count(high) and low <= high and source in SOURCES:
        return Requested(low, high, source, players if _count(players) else None)
    return None


def read_speaker_run(session_dir):
    """What the last speaker run found, looked for and noted; never raises. An unreadable file gives found None."""
    try:
        data = json.loads((session_dir / "work" / "diarization.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return SpeakerRun(None, None, ())
    labels = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(labels, list):
        return SpeakerRun(None, None, ())
    requested = data.get("requested")
    notes = data.get("engine_notes")
    return SpeakerRun(len(labels), _requested(requested) if isinstance(requested, dict) else None,
                      relevant_notes(notes) if isinstance(notes, list) else ())


def split_offer(run: SpeakerRun, talk: Mapping[str, float]) -> "SplitOffer | None":
    """The voice to offer to split further, or None; see DOMINANT_SHARE and MIN_SPLIT_HEADCOUNT."""
    if run.found is None:
        return None
    reference = run.requested.low if run.requested is not None and run.requested.low >= 1 else run.found
    minutes = {label: max(value, 0) for label, value in talk.items()}
    total = sum(minutes.values())
    if reference < MIN_SPLIT_HEADCOUNT or total <= 0:
        return None
    label = max(minutes, key=minutes.get)
    share = minutes[label] / total
    count = max(run.found, reference) + SPLIT_EXTRA
    if share < DOMINANT_SHARE or count > MAX_TYPED_VOICES:
        return None
    return SplitOffer(label, round(100 * share), count)
