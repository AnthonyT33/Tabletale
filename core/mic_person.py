"""Who is at this PC's microphone in one session: a name stored in the session folder."""
import json
from pathlib import Path

from core.fileio import atomic_write_json

MIC_PERSON_FILE = "mic_person.json"


def usable_name(name):
    """A dash is refused because it marks noise, whose lines are left out of the transcript."""
    return isinstance(name, str) and name.strip() not in ("", "-")


def read_mic_person(session_dir):
    """The stored name, or None when the file is absent or does not hold a usable one."""
    try:
        data = json.loads((Path(session_dir) / MIC_PERSON_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    person = data.get("person") if isinstance(data, dict) else None
    return person.strip() if usable_name(person) else None


def save_mic_person(session_dir, person):
    if not usable_name(person):
        raise ValueError(f"not a usable name: {person!r}")
    atomic_write_json(Path(session_dir) / MIC_PERSON_FILE, {"person": person})


def mic_person(session_dir, cfg):
    """The name the session's mic lines carry: the stored one, else the configured one."""
    return read_mic_person(session_dir) or cfg["session"]["my_name"]
