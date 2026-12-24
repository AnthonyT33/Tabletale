"""Who runs the game: the choice saved per campaign, the suggestion for it and the party the local AI is given.

A choice is `(found, name)`: `(False, None)` is no choice, `(True, None)` is "someone not in the party list".
"""
import json
from pathlib import Path

from core.fileio import atomic_write_json
from core.memory_audit import is_gm_title
from core.mic_person import usable_name
from core.voice_sample import UNREADABLE

GAME_MASTER_FILE = "game_master.json"
_NO_CHOICE = (False, None)


def saved_choice(campaign_dir):
    """The saved choice; a missing, damaged or other-version file is no choice."""
    try:
        data = json.loads((Path(campaign_dir) / GAME_MASTER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _NO_CHOICE
    if not isinstance(data, dict) or data.get("version") != 1 or "name" not in data:
        return _NO_CHOICE
    name = data["name"]
    return (True, name) if name is None or usable_name(name) else _NO_CHOICE


def save_choice(campaign_dir, name):
    """Store `name`, or None for someone not in the list; raises OSError."""
    atomic_write_json(Path(campaign_dir) / GAME_MASTER_FILE, {"version": 1, "name": name})


def suggest(party, sample_status_result, saved):
    """The choice to preselect: the saved one, else the voice sample's person, else the only player titled GM.

    A player's place in the list and the configured own name are deliberately not used.
    """
    person = None if sample_status_result == UNREADABLE else sample_status_result
    found, name = saved
    if found and (name is None or name in party or name == person):
        return saved
    if person is not None:
        return True, person
    titled = [player for player, character in party.items() if is_gm_title(character)]
    return (True, titled[0]) if len(titled) == 1 else _NO_CHOICE


def party_for_ai(party, game_master):
    """The party with every game-master title blanked, so no title is taken for a character.

    A title is blanked whoever holds it, so the result does not depend on `game_master`.
    """
    return {player: "" if is_gm_title(character) else character for player, character in party.items()}
