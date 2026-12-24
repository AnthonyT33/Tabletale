"""A campaign's memory folder: entities, plot hooks and saved-session list, with their exact TOML formats."""
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from core.campaign import toml_string
from core.memory_deleted import split_deleted
from core.memory_names import clean_aliases, name_key as name_key

MEMORY_DIR = "memory"
KINDS = ("person", "place", "faction", "item", "thread")
ALIGNED_KINDS = ("person", "faction")
ROLES = ("npc", "pc")
ALIGNMENTS = ("ally", "neutral", "enemy")
KNOWN_BY = ("dm", "party", "characters")
HOOK_STATUSES = ("open", "paid_off", "dropped")
HAND_FIELDS = ("status", "summary")
_HAND_MARKS = ((), ("status",), ("summary",), HAND_FIELDS)
ID_PATTERN = re.compile(r"(person|place|faction|item|thread|hook)(-[a-z0-9]+)+")

_MESSAGES = {
    "memory_file_unusable": "Couldn't read the campaign memory file {path}. Fix or move that file, then try again.",
    "memory_block_missing": "The pasted text has no campaign memory part "
                            "(the lines BEGIN CAMPAIGN MEMORY 1 and END CAMPAIGN MEMORY).",
    "memory_block_unreadable": "The campaign memory part of the pasted text couldn't be read. "
                               "Ask your AI to write it again in the requested format.",
    "memory_session_saved": "This session's campaign memory was already saved from a different paste. "
                            "To change it, edit the files in the campaign's memory folder.",
}


class CampaignMemoryError(ValueError):
    """The memory files or a pasted memory block can't be used; `str(e)` is a plain message with no pasted text."""

    def __init__(self, kind, path=None):
        super().__init__(_MESSAGES[kind].format(path=path))
        self.kind = kind
        self.path = path


@dataclass(frozen=True)
class AlignmentChange:
    value: str
    session: str


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    session: str
    in_game: bool = True
    known_by: str = "dm"
    characters: tuple = ()
    contradicts: str = ""
    by_hand: bool = False


@dataclass(frozen=True)
class Link:
    to: str
    relation: str
    session: str


@dataclass(frozen=True)
class Entity:
    id: str
    kind: str
    name: str
    aliases: tuple = ()
    role: str = ""
    player: str = ""
    voice: str = ""
    first_seen: str = ""
    status: str = ""
    summary: str = ""
    alignment: tuple = ()
    facts: tuple = ()
    links: tuple = ()
    background: str = ""
    removed_facts: tuple = ()
    by_hand: tuple = ()
    kind_by_hand: bool = False
    deleted: bool = False


@dataclass(frozen=True)
class Hook:
    id: str
    seed: str
    trigger: str
    status: str
    about: tuple
    session: str
    updated: str


@dataclass(frozen=True)
class MemoryStore:
    entities: dict
    hooks: tuple
    saved_sessions: frozenset
    deleted: dict = field(default_factory=dict)  # entries in no other list, by id


@dataclass(frozen=True)
class LogEntry:
    session: str
    saved_at: str
    in_world_date: str
    summary: str
    created: tuple
    updated: tuple
    facts: tuple
    hooks: tuple
    rejected: tuple


def make_id(prefix, text, taken):
    """`prefix-slug` for `text`, numbered `-2`, `-3`, ... when `taken` already holds it."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:48].strip("-") or "unnamed"
    base = f"{prefix}-{slug}"
    candidate, number = base, 2
    while candidate in taken:
        candidate = f"{base}-{number}"
        number += 1
    return candidate


def current_alignment(entity, session=None):
    """The alignment in force at `session` (the latest one when None), or None."""
    in_force = [a for a in entity.alignment if session is None or a.session <= session]
    return max(in_force, key=lambda a: a.session).value if in_force else None


def unheld(texts, facts):
    """`texts` without repeats and without any that one of `facts` says."""
    seen = {name_key(f.text) for f in facts}
    out = []
    for text in texts:
        if name_key(text) not in seen:
            seen.add(name_key(text))
            out.append(text)
    return tuple(out)


def _list(items):
    return "[" + ", ".join(toml_string(i) for i in items) + "]"


def _table(name, pairs):
    return f"\n[[{name}]]\n" + "".join(f"{key} = {value}\n" for key, value in pairs)


def entity_toml(entity):
    """The text of an entity's file."""
    s = toml_string
    lines = [("id", s(entity.id)), ("kind", s(entity.kind)), ("name", s(entity.name)),
             ("aliases", _list(entity.aliases))]
    if entity.kind == "person":
        lines += [("role", s(entity.role)), ("player", s(entity.player)), ("voice", s(entity.voice))]
    lines += [("first_seen", s(entity.first_seen)), ("status", s(entity.status)),
              ("summary", s(entity.summary))]
    if entity.by_hand:
        lines.append(("by_hand", _list(entity.by_hand)))
    if entity.kind_by_hand:
        lines.append(("kind_by_hand", "true"))
    if entity.background.strip():
        lines.append(("background", s(entity.background)))
    if entity.removed_facts:
        lines.append(("removed_facts", _list(entity.removed_facts)))
    if entity.deleted:
        lines.append(("deleted", "true"))
    out = "".join(f"{key} = {value}\n" for key, value in lines)
    for a in entity.alignment:
        out += _table("alignment", [("value", s(a.value)), ("session", s(a.session))])
    for f in entity.facts:
        pairs = [("id", s(f.id)), ("text", s(f.text)), ("session", s(f.session)),
                 ("in_game", "true" if f.in_game else "false"), ("known_by", s(f.known_by)),
                 ("characters", _list(f.characters)), ("contradicts", s(f.contradicts))]
        if f.by_hand:
            pairs.append(("by_hand", "true"))
        out += _table("fact", pairs)
    for link in entity.links:
        out += _table("link", [("to", s(link.to)), ("relation", s(link.relation)),
                               ("session", s(link.session))])
    return out


def hooks_toml(hooks):
    """The text of hooks.toml."""
    s = toml_string
    return "".join(_table("hook", [("id", s(h.id)), ("seed", s(h.seed)), ("trigger", s(h.trigger)),
                                   ("status", s(h.status)), ("about", _list(h.about)),
                                   ("session", s(h.session)), ("updated", s(h.updated))])
                   for h in hooks).lstrip("\n")


def log_toml(session, saved_at, in_world_date, summary, created, updated, facts, hooks, rejected):
    """The text of a session's log entry; `rejected` holds (section, reason, record_json) rows."""
    s = toml_string
    out = (f"session = {s(session)}\nsaved_at = {s(saved_at)}\nin_world_date = {s(in_world_date)}\n"
           f"summary = {s(summary)}\ncreated = {_list(created)}\nupdated = {_list(updated)}\n"
           f"facts = {_list(facts)}\nhooks = {_list(hooks)}\n")
    for section, reason, record in rejected:
        out += _table("rejected", [("section", s(section)), ("reason", s(reason)), ("record", s(record))])
    return out


def _check_keys(table, allowed):
    unknown = set(table) - set(allowed)
    if unknown:
        raise ValueError(f"unknown keys {sorted(unknown)}")


def _text(table, key, default=""):
    value = table.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be text")
    return value


def _texts(table, key):
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{key} must be a list of text")
    return tuple(value)


def _tables(table, key):
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ValueError(f"{key} must be a list of tables")
    return value


def _one_of(value, allowed, key):
    if value not in allowed:
        raise ValueError(f"bad {key}")
    return value


def _flag(table, key, default):
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    return value


def _fact(table):
    _check_keys(table, ("id", "text", "session", "in_game", "known_by", "characters", "contradicts", "by_hand"))
    in_game = _flag(table, "in_game", True)
    known_by = _one_of(_text(table, "known_by", "dm"), KNOWN_BY, "known_by")
    characters = _texts(table, "characters")
    if (known_by == "characters") != bool(characters):
        raise ValueError("characters must be listed exactly when known_by is characters")
    fact_id, text = _text(table, "id"), _text(table, "text")
    if not fact_id or not text:
        raise ValueError("a fact needs an id and text")
    return Fact(fact_id, text, _text(table, "session"), in_game, known_by, characters,
                _text(table, "contradicts"), _flag(table, "by_hand", False))


def _link(table):
    _check_keys(table, ("to", "relation", "session"))
    to, relation = _text(table, "to"), _text(table, "relation")
    if not ID_PATTERN.fullmatch(to) or not relation:
        raise ValueError("a link needs a target id and a relation")
    return Link(to, relation, _text(table, "session"))


def _entity(data, stem):
    _check_keys(data, ("id", "kind", "name", "aliases", "role", "player", "voice", "first_seen",
                       "status", "summary", "by_hand", "kind_by_hand", "background", "removed_facts", "deleted",
                       "alignment", "fact", "link"))
    entity_id, kind, name = _text(data, "id"), _text(data, "kind"), _text(data, "name")
    _one_of(kind, KINDS, "kind")
    kind_by_hand = _flag(data, "kind_by_hand", False)
    # the id keeps the kind the entry was created with; only a change by hand may part the two
    id_kinds = KINDS if kind_by_hand else (kind,)
    if entity_id != stem or not ID_PATTERN.fullmatch(entity_id) or entity_id.split("-", 1)[0] not in id_kinds \
            or not name:
        raise ValueError("bad id or name")
    person = kind == "person"
    if not person and {"role", "player", "voice", "background"} & set(data):
        raise ValueError("only a person has a role, player, voice or background")
    alignment = _tables(data, "alignment")
    if alignment and kind not in ALIGNED_KINDS:
        raise ValueError("this kind has no alignment")
    for a in alignment:
        _check_keys(a, ("value", "session"))
    facts = tuple(_fact(t) for t in _tables(data, "fact"))
    if len({f.id for f in facts}) != len(facts):
        raise ValueError("two facts share an id")
    by_hand = _texts(data, "by_hand")
    if by_hand not in _HAND_MARKS:
        raise ValueError("bad by_hand")
    return Entity(
        id=entity_id, kind=kind, name=name, aliases=_texts(data, "aliases"),
        role=_one_of(_text(data, "role", "npc"), ROLES, "role") if person else "",
        player=_text(data, "player") if person else "", voice=_text(data, "voice") if person else "",
        first_seen=_text(data, "first_seen"), status=_text(data, "status"), summary=_text(data, "summary"),
        alignment=tuple(AlignmentChange(_one_of(_text(a, "value"), ALIGNMENTS, "alignment"),
                                        _text(a, "session")) for a in alignment),
        facts=facts, links=tuple(_link(t) for t in _tables(data, "link")),
        background=_text(data, "background"), removed_facts=_texts(data, "removed_facts"), by_hand=by_hand,
        kind_by_hand=kind_by_hand, deleted=_flag(data, "deleted", False))


def _hooks(data):
    _check_keys(data, ("hook",))
    hooks = []
    for table in _tables(data, "hook"):
        _check_keys(table, ("id", "seed", "trigger", "status", "about", "session", "updated"))
        hook = Hook(_text(table, "id"), _text(table, "seed"), _text(table, "trigger"),
                    _one_of(_text(table, "status", "open"), HOOK_STATUSES, "status"),
                    _texts(table, "about"), _text(table, "session"), _text(table, "updated"))
        if not ID_PATTERN.fullmatch(hook.id) or not hook.id.startswith("hook-") or not hook.seed:
            raise ValueError("bad hook id or seed")
        hooks.append(hook)
    if len({h.id for h in hooks}) != len(hooks):
        raise ValueError("two hooks share an id")
    return tuple(hooks)


def _log_entry(data, stem):
    _check_keys(data, ("session", "saved_at", "in_world_date", "summary", "created", "updated", "facts",
                       "hooks", "rejected"))
    if _text(data, "session") != stem:
        raise ValueError("session must be the file name")
    rejected = []
    for table in _tables(data, "rejected"):
        _check_keys(table, ("section", "reason", "record"))
        rejected.append((_text(table, "section"), _text(table, "reason"), _text(table, "record")))
    return LogEntry(stem, _text(data, "saved_at"), _text(data, "in_world_date"), _text(data, "summary"),
                    _texts(data, "created"), _texts(data, "updated"), _texts(data, "facts"),
                    _texts(data, "hooks"), tuple(rejected))


def _read(path, parse):
    try:
        return parse(tomllib.loads(path.read_bytes().decode("utf-8-sig")))
    except (OSError, ValueError) as e:
        raise CampaignMemoryError("memory_file_unusable", path) from e


def _toml_files(folder):
    try:
        return sorted(p for p in folder.iterdir() if p.name.endswith(".toml") and p.is_file())
    except OSError as e:
        raise CampaignMemoryError("memory_file_unusable", folder) from e


def load_entity(campaign_dir, entity_id):
    """One entry as its file has it, with nothing left out."""
    path = Path(campaign_dir) / MEMORY_DIR / "entities" / f"{entity_id}.toml"
    return _read(path, lambda data: _entity(data, entity_id))


def load_store(campaign_dir):
    """Read the campaign's memory folder; never writes. No folder gives an empty store.

    Aliases the model copied with their brackets, deleted entries and references to them are left out; the files
    keep them until next written.
    """
    memory = Path(campaign_dir) / MEMORY_DIR
    empty = MemoryStore({}, (), frozenset())
    if not memory.exists():
        return empty
    if not memory.is_dir():
        raise CampaignMemoryError("memory_file_unusable", memory)
    entities = {}
    folder = memory / "entities"
    if folder.exists():
        if not folder.is_dir():
            raise CampaignMemoryError("memory_file_unusable", folder)
        for path in _toml_files(folder):
            entities[path.stem] = _read(path, lambda data, stem=path.stem: _entity(data, stem))
    hooks_path = memory / "hooks.toml"
    hooks = _read(hooks_path, _hooks) if hooks_path.exists() else ()
    log = memory / "log"
    sessions = frozenset(p.stem for p in _toml_files(log)) if log.is_dir() else frozenset()
    entities, hooks, deleted = split_deleted(clean_aliases(entities), hooks)
    return MemoryStore(entities, hooks, sessions, deleted)


def load_log_entry(path):
    """One session's log entry, from its file."""
    return _read(path, lambda data: _log_entry(data, path.stem))


def load_log(campaign_dir):
    """The campaign's session log entries, oldest session first; never writes. No log folder gives `()`."""
    log = Path(campaign_dir) / MEMORY_DIR / "log"
    if not log.is_dir():
        return ()
    return tuple(load_log_entry(path) for path in _toml_files(log))
