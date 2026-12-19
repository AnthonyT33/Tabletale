"""Campaign-memory fixtures: a campaign with two session folders, paste builders and file readers."""
import json
import tomllib
from datetime import datetime
from types import SimpleNamespace

S = "2026-12-01_1900"
S2 = "2026-12-08_1900"
PARTY = {"Quinn": "Dungeon Master", "Dave": "Thorin"}
NOW = datetime(2026, 12, 2, 10, 30, 5)
NOW2 = datetime(2026, 12, 9, 9, 0, 0)
SAVED_AT = "2026-12-02T10:30:05"
BEGIN = "BEGIN CAMPAIGN MEMORY 1"
END = "END CAMPAIGN MEMORY"

MESSAGES = {
    "memory_block_missing": "The pasted text has no campaign memory part "
                            "(the lines BEGIN CAMPAIGN MEMORY 1 and END CAMPAIGN MEMORY).",
    "memory_block_unreadable": "The campaign memory part of the pasted text couldn't be read. "
                               "Ask your AI to write it again in the requested format.",
    "memory_session_saved": "This session's campaign memory was already saved from a different paste. "
                            "To change it, edit the files in the campaign's memory folder.",
}


def unusable_message(path):
    return f"Couldn't read the campaign memory file {path}. Fix or move that file, then try again."


def assert_memory_error(caught, kind, path=None):
    from core.memory_store import CampaignMemoryError
    error = caught.value
    assert isinstance(error, CampaignMemoryError)
    assert isinstance(error, ValueError)
    assert error.kind == kind
    assert str(error) == (unusable_message(path) if kind == "memory_file_unusable"
                          else MESSAGES[kind])
    if kind == "memory_file_unusable":
        assert error.path == path


def make_camp(root):
    campaign = root / "data" / "Camp"
    first = campaign / "sessions" / S
    second = campaign / "sessions" / S2
    first.mkdir(parents=True)
    second.mkdir()
    (campaign / "campaign_notes.md").write_bytes(b"OLD\r\n")
    return SimpleNamespace(root=root, dir=campaign, s=first, s2=second)


def paste(obj, notes="NOTES"):
    return notes + "\n\n```\n" + BEGIN + "\n" + json.dumps(obj) + "\n" + END + "\n```\n"


def ingest(camp, folder, obj, party=PARTY, now=NOW, notes="NOTES"):
    from core.memory_ingest import ingest_paste
    raw = obj if isinstance(obj, str) else paste(obj, notes)
    return ingest_paste(camp.dir, folder, raw, party, now)


def memory_dir(camp):
    return camp.dir / "memory"


def read_toml(path):
    return tomllib.loads(path.read_bytes().decode("utf-8"))


def read_entity(camp, entity_id):
    return read_toml(memory_dir(camp) / "entities" / f"{entity_id}.toml")


def entity_ids(camp):
    folder = memory_dir(camp) / "entities"
    return sorted(p.stem for p in folder.glob("*.toml")) if folder.is_dir() else []


def read_hooks(camp):
    path = memory_dir(camp) / "hooks.toml"
    return read_toml(path).get("hook", []) if path.exists() else []


def read_log(camp, session=S):
    return read_toml(memory_dir(camp) / "log" / f"{session}.toml")


def fact(fact_id, text, **over):
    return {"id": fact_id, "text": text, "session": S, "in_game": True, "known_by": "dm",
            "characters": [], "contradicts": "", **over}


def facts_of(camp, entity_id):
    return [{"characters": [], "contradicts": "", "in_game": True, "known_by": "dm", **f}
            for f in read_entity(camp, entity_id).get("fact", [])]


def lst(items):
    return "[" + ", ".join(json.dumps(i, ensure_ascii=False) for i in items) + "]"


def alignment_table(value, session):
    return f'\n[[alignment]]\nvalue = "{value}"\nsession = "{session}"\n'


def entity_text(entity_id, kind, name, aliases=(), first_seen=S, status="", summary="", voice="",
                tables=""):
    person = f'role = "npc"\nplayer = ""\nvoice = {json.dumps(voice)}\n' if kind == "person" else ""
    return (f'id = "{entity_id}"\nkind = "{kind}"\nname = {json.dumps(name, ensure_ascii=False)}\n'
            f"aliases = {lst(aliases)}\n{person}first_seen = \"{first_seen}\"\n"
            f'status = {json.dumps(status)}\nsummary = {json.dumps(summary)}\n{tables}')


def write_entity(camp, entity_id, kind, name, **kw):
    path = memory_dir(camp) / "entities" / f"{entity_id}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(entity_text(entity_id, kind, name, **kw).encode("utf-8"))
    return path


FIRST_SESSION_BLOCK = {
    "session_summary": "Arrived.",
    "entities": [
        {"name": "Lord Vael", "kind": "person", "role": "npc", "aliases": ["the Baron"],
         "alignment": "enemy"},
        {"name": "Thornwick", "kind": "place"},
        {"name": "Thorin", "kind": "person", "role": "npc"},
    ],
    "facts": [
        {"about": "the Baron", "text": "Lord Vael banned weapons inside the town walls.",
         "known_by": "party"},
        {"about": "Thornwick", "text": "Zoë says the gate is cursed.", "known_by": ["Thorin"],
         "in_game": False},
    ],
    "links": [{"from": "Lord Vael", "to": "Thornwick", "relation": "rules"}],
    "hooks": [{"seed": "The mill hides a crypt.", "trigger": "When the party returns.",
               "status": "open", "about": ["Lord Vael"]}],
}

FIRST_HOOK = {"id": "hook-the-mill-hides-a-crypt", "seed": "The mill hides a crypt.",
            "trigger": "When the party returns.", "status": "open", "about": ["person-lord-vael"],
            "session": S, "updated": S}
