"""Loading and validating the files the naming screen reads, with no Qt and no screen state."""
import json
import math

import numpy as np

from app.messages import MESSAGES
from core.campaign import CampaignFileError, overlay_campaign
from core.memory_store import CampaignMemoryError, load_store
from core.voice_clips import CLIPS_PER_VOICE, clip_name


class NamingUnavailable(Exception):
    """The screen cannot open; `kind` is the MESSAGES key that says why."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _valid_row(row):
    return (isinstance(row, dict) and isinstance(row.get("name"), str)
            and isinstance(row.get("placeholder"), str) and _number(row.get("talk_minutes"))
            and (row.get("matched_voiceprint") is None or _number(row["matched_voiceprint"]))
            and all(isinstance(row[k], str) for k in ("character", "character_id") if k in row))


def load_session(session_dir):
    """(speakers, labels, centroids) of a processed session, or NamingUnavailable."""
    try:
        speakers = _read_json(session_dir / "speakers.json")
        diarization = _read_json(session_dir / "work" / "diarization.json")
        centroids = np.load(session_dir / "work" / "embeddings.npy", allow_pickle=False)
        labels = diarization["labels"]
    except (OSError, ValueError, KeyError, TypeError, EOFError) as e:
        raise NamingUnavailable("naming_unreadable") from e
    if (not isinstance(speakers, dict) or not all(_valid_row(r) for r in speakers.values())
            or not isinstance(labels, list) or not all(isinstance(x, str) for x in labels)
            or not isinstance(centroids, np.ndarray) or not np.issubdtype(centroids.dtype, np.number)
            or centroids.ndim != 2 or centroids.shape[0] != len(labels)):
        raise NamingUnavailable("naming_unreadable")
    if not speakers:
        raise NamingUnavailable("naming_no_voices")
    return speakers, labels, centroids


def _valid_voiceprint(entry):
    count = entry.get("count") if isinstance(entry, dict) else None
    return (isinstance(entry, dict) and isinstance(entry.get("embedding"), list)
            and isinstance(count, int) and not isinstance(count, bool) and count >= 1)


def load_voiceprints(path):
    if not path.exists():
        return {}
    try:
        prints = _read_json(path)
    except (OSError, ValueError) as e:
        raise NamingUnavailable("naming_voiceprints_unreadable") from e
    if not isinstance(prints, dict) or not all(_valid_voiceprint(v) for v in prints.values()):
        raise NamingUnavailable("naming_voiceprints_unreadable")
    return prints


def party_names(campaign_dir):
    try:
        return list(overlay_campaign({}, campaign_dir).get("party", {}))
    except CampaignFileError:
        return []


def load_people(campaign_dir):
    """The campaign memory's people, in store order; a CampaignMemoryError propagates."""
    return tuple(e for e in load_store(campaign_dir).entities.values() if e.kind == "person")


def people_or_notice(campaign_dir):
    """`(people, notice)`: an unreadable memory folder gives no people and the message saying so."""
    try:
        return load_people(campaign_dir), ""
    except CampaignMemoryError as e:
        return (), MESSAGES["naming_memory_unreadable"].format(path=e.path)


def clip_available(session_dir, label):
    folder = session_dir / "speakers"
    clip = folder / f"{label}.flac"
    try:
        return clip.is_file() and clip.resolve().parent == folder.resolve()
    except (OSError, ValueError):
        return False


def clip_paths(session_dir, label):
    """The existing clip files of a voice in clip order; a name that is not a plain file in `speakers/` is skipped."""
    folder = session_dir / "speakers"
    found = []
    for k in range(1, CLIPS_PER_VOICE + 1):
        clip = folder / clip_name(label, k)
        try:
            if clip.is_file() and clip.resolve().parent == folder.resolve():
                found.append(clip)
        except (OSError, ValueError):
            continue
    return found
