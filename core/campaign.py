"""A campaign folder's campaign.toml: checking the players, call size and glossary, rendering and saving the file."""
import tomllib
from pathlib import Path

from core.fileio import atomic_write_text

CAMPAIGN_FILE = "campaign.toml"
DEFAULT_GLOSSARY = ("A tabletop role-playing game on Roll20. Dungeon Master, initiative, saving throw, d20, "
                    "hit points, armor class.")
LEGACY_GLOSSARY = ("A Dungeons & Dragons game on Roll20. Dungeon Master, initiative, saving throw, d20, "
                   "hit points, armor class.")
GLOSSARY_LIMIT = 400


class CampaignFileError(ValueError):
    """campaign.toml can't be used; `str(e)` is a plain message for the user."""
    kind = "campaign_file_unusable"


class PartyError(ValueError):
    """The players can't be saved; `kind` is a MESSAGES key and `name` is set for a duplicate."""

    def __init__(self, kind, name=None):
        super().__init__(kind)
        self.kind = kind
        self.name = name


def clean_party(rows):
    """{name: character} in row order from (name, character) rows; fully blank rows are skipped."""
    party = {}
    seen = {}
    for name, character in rows:
        if not isinstance(name, str) or not isinstance(character, str):
            raise ValueError("player name and character must be text")
        name, character = name.strip(), character.strip()
        if not name and not character:
            continue
        if not name:
            raise PartyError("players_blank_name")
        key = name.casefold()
        if key in seen:
            raise PartyError("players_duplicate", name=seen[key])
        seen[key] = name
        party[name] = character
    return party


def toml_string(text):
    """`text` as a TOML basic string: backslash, quote and control characters escaped."""
    out = []
    for c in text:
        if c == "\\":
            out.append("\\\\")
        elif c == '"':
            out.append('\\"')
        elif ord(c) < 0x20 or ord(c) == 0x7F:
            out.append(f"\\u{ord(c):04X}")
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


def party_toml(party):
    """The text of a campaign.toml holding `party`."""
    return "[party]\n" + "".join(f"{toml_string(name)} = {toml_string(character)}\n"
                                 for name, character in party.items())


def default_on_call(rows):
    """How many other people are on the call by default: the named rows minus the DM's, at least 1."""
    return max(1, sum(1 for name, _character in rows if name.strip()) - 1)


def clean_on_call(text):
    """The number of other people on the call from what was typed; PartyError("on_call_invalid") if not a whole number >= 1."""
    if not isinstance(text, str):
        raise ValueError("the call size must be text")
    text = text.strip()
    if not (text and text.isascii() and text.isdigit() and int(text) >= 1):
        raise PartyError("on_call_invalid")
    return int(text)


def clean_glossary(text):
    """The glossary with every run of whitespace folded to one space and the ends trimmed."""
    if not isinstance(text, str):
        raise ValueError("the glossary must be text")
    return " ".join(text.split())


def glossary_prompt(text):
    """The Whisper prompt for the names typed: DEFAULT_GLOSSARY, then the folded names; PartyError("glossary_too_long") over GLOSSARY_LIMIT."""
    folded = clean_glossary(text)
    if len(folded) > GLOSSARY_LIMIT:
        raise PartyError("glossary_too_long")
    return DEFAULT_GLOSSARY + " " + folded if folded else DEFAULT_GLOSSARY


def whisper_prompts(prompt):
    """Whisper's `initial_prompt` and `hotwords` for a stored prompt: a leading built-in default stays the prompt, the names after it become hotwords."""
    if prompt is None:
        return {"initial_prompt": None, "hotwords": None}
    if not isinstance(prompt, str):
        return {"initial_prompt": prompt or None, "hotwords": None}
    folded = clean_glossary(prompt)
    for known in (DEFAULT_GLOSSARY, LEGACY_GLOSSARY):
        if folded == known:
            return {"initial_prompt": known, "hotwords": None}
        if folded.startswith(known + " "):
            return {"initial_prompt": known, "hotwords": folded[len(known) + 1:]}
    return {"initial_prompt": None, "hotwords": folded or None}


def campaign_toml(party, on_call, glossary):
    """The text of a campaign.toml: the `[party]` table, then `[final]` with the call size and glossary."""
    if not isinstance(on_call, int) or isinstance(on_call, bool) or on_call < 1:
        raise ValueError("on_call must be a whole number of at least 1")
    if not isinstance(glossary, str):
        raise ValueError("the glossary must be text")
    return (party_toml(party) + "\n[final]\n" + f"num_table_speakers = {on_call}\n"
            + "initial_prompt = " + toml_string(glossary) + "\n")


def save_campaign(folder, party, on_call, glossary):
    """Write `folder`/campaign.toml, replacing any old one; the folder must exist."""
    atomic_write_text(Path(folder) / CAMPAIGN_FILE, campaign_toml(party, on_call, glossary))


def _picked_final(data):
    final = data.get("final", {})
    if not isinstance(final, dict):
        raise ValueError("final is not a table")
    picked = {}
    if "num_table_speakers" in final:
        count = final["num_table_speakers"]
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError("num_table_speakers is not a whole number >= 0")
        picked["num_table_speakers"] = count
    if "initial_prompt" in final:
        if not isinstance(final["initial_prompt"], str):
            raise ValueError("initial_prompt is not text")
        picked["initial_prompt"] = final["initial_prompt"]
    return picked


def _picked_party(data):
    party = data.get("party")
    if party is None:
        return None
    if not isinstance(party, dict):
        raise ValueError("party is not a table")
    for name, character in party.items():
        if not name.strip() or not isinstance(character, str):
            raise ValueError("every player needs a name and a text character")
    return dict(party)


def _overlay(cfg, campaign_dir, with_party):
    path = Path(campaign_dir) / CAMPAIGN_FILE
    try:
        try:
            data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
        except FileNotFoundError:
            data = {}
        picked = _picked_final(data)
        party = _picked_party(data) if with_party else None
    except (OSError, ValueError) as e:
        raise CampaignFileError(f"Couldn't use the campaign settings in {path}. "
                                "Fix the file, or redo the campaign step from the app's Setup menu.") from e
    out = {**cfg, "final": {**cfg.get("final", {}), **picked}}
    if party is not None:
        out["party"] = party
        if party:
            out["session"] = {**cfg.get("session", {}), "my_name": next(iter(party))}
    return out


def overlay_campaign_final(cfg, campaign_dir):
    """A copy of `cfg` with the campaign's call size and glossary laid over `final`; no file leaves it as is.

    Only those two keys are taken, so a hand-edited campaign.toml can't set a token or a model.
    """
    return _overlay(cfg, campaign_dir, False)


def overlay_campaign(cfg, campaign_dir):
    """Like `overlay_campaign_final`, and a `[party]` table replaces the party with its first player as the DM."""
    return _overlay(cfg, campaign_dir, True)
