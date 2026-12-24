"""The owner's hand changes to the campaign memory: each writes one entry's file, after a copy once a day."""
import re
from dataclasses import replace
from pathlib import Path

from core.memory_audit import is_gm_title
from core.memory_backup import BACKUPS_FOLDER, back_up_memory
from core.memory_names import as_player_character, bare_name, name_key, plays_pairs, resolve
from core.memory_paths import MemoryPathError, check_memory_file, memory_path, write_memory_file
from core.memory_store import (ALIGNED_KINDS, HAND_FIELDS, Entity, Fact, entity_toml, load_entity, load_store,
                               make_id, unheld)

BACKGROUND_LIMIT = 2000
FACT_LIMIT = 300
DETAIL_LIMIT = 300
NAME_LIMIT = 100
NAMES_LIMIT = 300
ENTRY_LIMITS = (NAME_LIMIT, NAMES_LIMIT, DETAIL_LIMIT)  # in the order of `entry_lengths`
_UNWRITABLE = re.compile("[\x00\ud800-\udfff]")


class EditError(Exception):
    """A change that was refused, with nothing written; `kind` says why."""

    def __init__(self, kind, typed="", entry=None):
        super().__init__(kind)
        self.kind = kind
        self.typed = typed  # the typed name that is taken
        self.entry = entry  # the stored entry that has it
        self.entry_id = entry.id if entry else None


def _clean(text):
    return _UNWRITABLE.sub("\ufffd", text.replace("\r\n", "\n").replace("\r", "\n"))


def clean_background(text):
    """A background as it would be saved: paragraphs kept, outer blank space gone."""
    return _clean(text).strip()


def clean_fact(text):
    """A fact as it would be saved: one line."""
    return " ".join(_clean(text).split())


def find_character(store, character):
    """The stored person who is `character`: a pc first, then a match on the name itself, then the lowest id."""
    key = name_key(character)
    found = [e for e in store.entities.values()
             if e.kind == "person" and key in {name_key(n) for n in (e.name, *e.aliases)}]
    return min(found, key=lambda e: (e.role != "pc", name_key(e.name) != key, e.id), default=None)


def _copy_once_a_day(campaign_dir, now):
    backups = Path(campaign_dir) / BACKUPS_FOLDER
    todays = re.compile(rf"{now:%Y-%m-%d}_\d{{6}}-edit(-\d+)?")
    if not (backups.is_dir() and any(todays.fullmatch(p.name) for p in backups.iterdir())):
        back_up_memory(campaign_dir, "edit", now)


def _write(campaign_dir, entity, now):
    parts = ("entities", f"{entity.id}.toml")
    try:
        # refuses a linked folder before the copy is made or a folder created
        folder = memory_path(campaign_dir, *parts).parent
        if folder.is_dir():
            check_memory_file(campaign_dir, parts)
        _copy_once_a_day(campaign_dir, now)
        folder.mkdir(parents=True, exist_ok=True)
        write_memory_file(campaign_dir, parts, entity_toml(entity))
    except (OSError, MemoryPathError) as e:
        raise EditError("not_saved") from e


def _checked(text, unchanged=None):
    """The fact text to save; the length limit does not apply to text left as it was."""
    folded = clean_fact(text)
    if not folded:
        raise EditError("blank")
    if folded != unchanged and len(folded) > FACT_LIMIT:
        raise EditError("too_long")
    return folded


def _entry(campaign_dir, entity_id, shown=None):
    """The entry as it is on disk now; `shown`, when given, must still be one of its facts."""
    entity = load_store(campaign_dir).entities.get(entity_id)
    if entity is None or (shown is not None and shown not in entity.facts):
        raise EditError("changed")
    return entity


def _refuse_duplicate(facts, text):
    if any(name_key(f.text) == name_key(text) for f in facts):
        raise EditError("duplicate_fact")


def add_fact(campaign_dir, entity_id, text, known_by, now):
    """Append a hand-written fact known to the DM or the party."""
    text = _checked(text)
    entity = _entry(campaign_dir, entity_id)
    _refuse_duplicate(entity.facts, text)
    taken = {f.id for f in entity.facts}
    number = 1
    while f"hand-{number}" in taken:
        number += 1
    facts = entity.facts + (Fact(f"hand-{number}", text, "", known_by=known_by, by_hand=True),)
    _write(campaign_dir, replace(entity, facts=facts, removed_facts=unheld(entity.removed_facts, facts)), now)


def change_fact(campaign_dir, entity_id, shown, text, known_by, now):
    """Rewrite the fact `shown`; `known_by="characters"` keeps the characters it already names."""
    text = _checked(text, unchanged=clean_fact(shown.text))
    entity = _entry(campaign_dir, entity_id, shown)
    if name_key(text) != name_key(shown.text):
        _refuse_duplicate([f for f in entity.facts if f.id != shown.id], text)
    characters = shown.characters if known_by == "characters" else ()
    new = replace(shown, text=text, known_by=known_by, characters=characters, by_hand=True)
    facts = tuple(new if f.id == shown.id else f for f in entity.facts)
    removed = unheld((*entity.removed_facts, shown.text), facts)
    _write(campaign_dir, replace(entity, facts=facts, removed_facts=removed), now)


def delete_fact(campaign_dir, entity_id, shown, now):
    """Remove the fact `shown` and remember its wording, so no later AI run brings it back."""
    entity = _entry(campaign_dir, entity_id, shown)
    facts = tuple(f for f in entity.facts if f.id != shown.id)
    removed = unheld((*entity.removed_facts, shown.text), facts)
    _write(campaign_dir, replace(entity, facts=facts, removed_facts=removed), now)


def save_details(campaign_dir, entity_id, shown_status, shown_summary, status, summary, now):
    """Save the status and summary that differ from those shown; a text is marked as the owner's, a blank is not.

    A text left as shown is neither written, measured nor compared with what is on disk.
    """
    texts = zip(HAND_FIELDS, (shown_status, shown_summary), (status, summary))
    changed = {field: (shown, clean_fact(text)) for field, shown, text in texts
               if clean_fact(text) != clean_fact(shown)}
    if any(len(text) > DETAIL_LIMIT for _, text in changed.values()):
        raise EditError("too_long")
    entity = _entry(campaign_dir, entity_id)
    if any(getattr(entity, field) != shown for field, (shown, _) in changed.items()):
        raise EditError("changed")
    if not changed:
        return
    marks = set(entity.by_hand)
    for field, (_, text) in changed.items():
        marks = marks | {field} if text else marks - {field}
        entity = replace(entity, **{field: text})
    _write(campaign_dir, replace(entity, by_hand=tuple(f for f in HAND_FIELDS if f in marks)), now)


def save_background(campaign_dir, character, player, text, shown, now, *, entity_id=None):
    """Set or clear a character's background, creating their entry if there is none.

    `entity_id` names the entry the text was shown from; without it, or once it is gone, `character` is looked up.
    """
    text = clean_background(text)
    if len(text) > BACKGROUND_LIMIT:
        raise EditError("too_long")
    store = load_store(campaign_dir)
    entity = store.entities.get(entity_id) or find_character(store, character)
    if (entity.background if entity else "") != shown:
        raise EditError("changed")
    if text == shown:
        return
    if entity is None:
        name = clean_fact(character)
        taken = {*store.entities, *store.deleted}
        entity = Entity(make_id("person", name, taken), "person", name, role="pc", player=player)
    _write(campaign_dir, replace(entity, background=text), now)


def entry_names(name, other_names, plays=frozenset()):
    """A new entry's name and other names as they would be saved."""
    name = bare_name(clean_fact(name), plays)
    others = {}
    for other in other_names:
        other = bare_name(clean_fact(other), plays)
        if name_key(other) not in ("", name_key(name)):
            others.setdefault(name_key(other), other)
    return name, tuple(others.values())


def entry_lengths(name, aliases, summary):
    """The lengths the limits apply to; other names count joined, as the AI is shown them."""
    return len(name), len(", ".join(aliases)), len(summary)


def add_entry(campaign_dir, kind, name, other_names, summary, party, now):
    """Write a new person, place or faction and return its id; no name may already mean someone or something."""
    store = load_store(campaign_dir)
    plays = plays_pairs(store.entities.values(), party)
    typed = [text for text in map(clean_fact, (name, *other_names)) if text]
    name, aliases = entry_names(name, other_names, plays)
    summary = clean_fact(summary)
    if not name:
        raise EditError("blank")
    if any(length > limit for length, limit in zip(entry_lengths(name, aliases, summary), ENTRY_LIMITS)):
        raise EditError("too_long")
    characters = {name_key(c) for c in party.values()}
    for text in typed:
        if name_key(bare_name(text, plays)) in characters:
            raise EditError("player_character", text)
    for text in typed:
        found = resolve(store.entities, text, plays)
        if found:
            raise EditError("exists", text, store.entities[found[0]])
    # ignoring case: on Windows a hand-named file differing only in case is the same file
    entity_id = make_id(kind, name, {taken.casefold() for taken in (*store.entities, *store.deleted)})
    _write(campaign_dir, Entity(entity_id, kind, name, aliases=aliases, role="npc" if kind == "person" else "",
                                summary=summary, by_hand=("summary",) if summary else ()), now)
    return entity_id


def _characters(party):
    """The settings' player characters; a game-master title is not one."""
    return [c for c in party.values() if name_key(c) and not is_gm_title(c)]


def own_characters(store, entity_id, party):
    """The name keys of the player characters whose entry this is."""
    return {name_key(c) for c in _characters(party)
            if (found := find_character(store, c)) is not None and found.id == entity_id}


def old_name_rule(store, entity, new, party):
    """`(rule, old)` for renaming `entity` to `new`, `old` being its name as it would be kept.

    The rule is "" when the two are the same text, "always" or "never" when the old name must or must not stay
    as another name, and "choice" when that is the owner's to decide.
    """
    plays = plays_pairs(store.entities.values(), party)
    old = bare_name(clean_fact(entity.name), plays)
    key = name_key(old)
    if key == name_key(new):
        return "", old
    if key in own_characters(store, entity.id, party):
        return "always", old
    taken = key in map(name_key, _characters(party)) or any(i != entity.id for i in resolve(store.entities, old, plays))
    return ("never" if taken else "choice"), old


def _as_kind(entity, kind):
    """`entity` as a `kind`, without what that kind can't hold."""
    return replace(entity, kind=kind, kind_by_hand=True, role="npc" if kind == "person" else "", player="", voice="",
                   alignment=entity.alignment if kind in ALIGNED_KINDS else ())


def rename_entry(campaign_dir, entity_id, shown_name, shown_kind, name, kind, keep_old, party, now):
    """Save a new name, a new kind or both in one write; `keep_old` keeps the old name where that is a choice."""
    store = load_store(campaign_dir)
    entity = store.entities.get(entity_id)
    if entity is None or (entity.name, entity.kind) != (shown_name, shown_kind):
        raise EditError("changed")
    renamed = clean_fact(name) != clean_fact(shown_name)
    if not renamed and kind == entity.kind:
        return
    plays = plays_pairs(store.entities.values(), party)
    new = entry_names(name, (), plays)[0] if renamed else entity.name
    if renamed and not new:
        raise EditError("blank")
    if renamed and len(new) > NAME_LIMIT:
        raise EditError("too_long")
    if kind != "person":
        if own_characters(store, entity_id, party):
            raise EditError("player_character")
        if name_key(new) in map(name_key, _characters(party)):
            raise EditError("player_character", clean_fact(name))
        if entity.background.strip():
            raise EditError("has_background")
    if name_key(new) != name_key(entity.name):
        typed = clean_fact(name)
        for other in resolve(store.entities, typed, plays):
            if other != entity_id:
                raise EditError("exists", typed, store.entities[other])
    changed = entity
    if renamed:
        rule, old = old_name_rule(store, entity, new, party)
        aliases = tuple(a for a in entity.aliases if name_key(a) != name_key(new))
        if (rule == "always" or (rule == "choice" and keep_old)) and name_key(old) not in map(name_key, aliases):
            aliases += (old,)
        changed = replace(changed, name=new, aliases=aliases)
    if kind != entity.kind:
        changed = _as_kind(changed, kind)
    _write(campaign_dir, as_player_character(changed, party), now)


def delete_entry(campaign_dir, shown, party, now):
    """Mark the entry `shown` as deleted; its file stays, so that no later notes can add it again."""
    store = load_store(campaign_dir)
    if store.entities.get(shown.id) != shown:
        raise EditError("changed")
    if own_characters(store, shown.id, party):
        raise EditError("player_character")
    _write(campaign_dir, replace(load_entity(campaign_dir, shown.id), deleted=True), now)
