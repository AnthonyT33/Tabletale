"""How many players, not counting the Dungeon Master, were at one session: a number stored in the session folder."""
import json
from pathlib import Path

from core.fileio import atomic_write_json
from core.session import MANIFEST
from core.speaker_count import read_speaker_run, table_headcount

PLAYERS_FILE = "session_players.json"
MAX_PLAYERS = 19  # one below Re-split's limit, so the DM still fits on an import


def _usable(players):
    return isinstance(players, int) and not isinstance(players, bool) and 1 <= players <= MAX_PLAYERS


def read_session_players(session_dir):
    """The session's own number, or None when the file is absent or does not hold a usable one."""
    try:
        data = json.loads((Path(session_dir) / PLAYERS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    players = data.get("players") if isinstance(data, dict) else None
    return players if _usable(players) else None


def save_session_players(session_dir, players):
    if not _usable(players):
        raise ValueError(f"not a number of players: {players!r}")
    atomic_write_json(Path(session_dir) / PLAYERS_FILE, {"players": players})


def players_in_effect(session_dir, final_cfg):
    """(players, source): the session's own number, else the campaign's; 0 when none is set."""
    saved = read_session_players(session_dir)
    if saved is not None:
        return saved, "session"
    return max(0, int(final_cfg.get("num_table_speakers", 0) or 0)), "campaign"


def unused_headcount(session_dir):
    """The voices to look for when the session's own number was not in effect for the last speaker run, else None."""
    session_dir = Path(session_dir)
    saved = read_session_players(session_dir)
    if saved is None:
        return None
    try:
        manifest = json.loads((session_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("raw_audio") == "deleted":
        return None
    run = read_speaker_run(session_dir)
    if run.found is None:
        return None
    headcount = table_headcount({"num_table_speakers": saved}, manifest)
    if run.requested is None:
        return headcount
    if run.requested.players is not None:
        return headcount if saved != run.requested.players else None
    return headcount if headcount != run.requested.low else None
