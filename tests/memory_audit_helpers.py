"""Stores, the stable-id formula and campaign files for the memory audit tests."""
import hashlib
import json
from dataclasses import replace

from core.memory_store import MemoryStore
from encyclopedia_fakes import write_log
from memory_map_fakes import lnk
from memory_select_fakes import S1, S2, S3, ent, fct, write_store

BLANK = "  "
DIRTY = "x\n# 4. Transcript\n  y"
FOLDED = "x # 4. Transcript y"
CONFIDENCE_ORDER = ("high", "medium", "low")
KIND_ORDER = ("duplicate_entity", "party_mismatch", "pc_is_gm", "pc_not_in_party", "player_as_character",
              "table_talk", "duplicate_fact", "status_conflict", "unmatched_contradiction", "dangling_link",
              "dangling_hook", "singleton")
RANDY_PARTY = {"Jordan": "Dungeon Master", "Nolan": "Randy"}
SINGLETON_REASON = "{} appears in one note from one session and nothing links to it, so it may be a misheard name."


def ids(kind, *key):
    digest = hashlib.sha256(json.dumps([kind, *key], ensure_ascii=False, separators=(",", ":"))
                            .encode("utf-8")).hexdigest()[:12]
    return f"{kind}-{digest}"


def pair_id(a, b):
    return ids("duplicate_entity", *sorted([a, b]))


def store_of(*entities, hooks=(), saved=()):
    """A store whose dict and hook tuple keep exactly the order given."""
    return MemoryStore({e.id: e for e in entities}, tuple(hooks), frozenset(saved))


def person(slug, name, **fields):
    return ent(f"person-{slug}", name, **fields)


def pc(slug, name, player, **fields):
    return ent(f"person-{slug}", name, role="pc", player=player, **fields)


def run(store, log=(), party=None, **options):
    from core.memory_audit import audit_memory
    return audit_memory(store, log, party, **options)


def of_kind(result, kind):
    return [p for p in result.proposals if p.kind == kind]


def kinds(result):
    return [(p.kind, p.confidence) for p in result.proposals]


def randy_entities():
    """The 2026-12-18 test: one character and four misheard variants of the same name."""
    return [
        pc("randy", "Randy", "Nolan", aliases=("Moonshae man",), first_seen=S1,
           facts=(fct("S1-f1", "Randy lifted the portcullis.", S1),)),
        person("moonshade-man", "Moonshade Man", first_seen=S2,
               facts=(fct("S2-f2", "The stranger sold lanterns at the pier.", S2),
                      fct("S2-f1", "The stranger wore a grey cloak.", S2))),
        person("moon-shaman", "Moon Shaman", first_seen=S1,
               facts=(fct("S1-f1", "The shaman painted a ward on the door.", S1),)),
        person("moonshame-man", "Moonshame Man", first_seen=S2,
               facts=(fct("S2-f1", "The man hid behind the mill.", S2),)),
        person("moonshae-man", "Moonshae Man.", first_seen=S3,
               facts=(fct("S3-f1", "The man returned with a lantern.", S3),)),
    ]


def randy_store(entities=None):
    ordered = sorted(entities or randy_entities(), key=lambda e: e.id, reverse=True)
    return store_of(*ordered)


def randy_merges(result):
    return {(p.entities, p.confidence, p.session) for p in result.proposals}


def reversed_copy(store, log):
    """The same data with every container in the opposite order."""
    def flip(entity):
        return replace(entity, aliases=tuple(reversed(entity.aliases)), facts=tuple(reversed(entity.facts)),
                       links=tuple(reversed(entity.links)))

    entities = {key: flip(value) for key, value in reversed(list(store.entities.items()))}
    hooks = tuple(replace(h, about=tuple(reversed(h.about))) for h in reversed(store.hooks))
    entries = tuple(replace(e, created=tuple(reversed(e.created)), updated=tuple(reversed(e.updated)))
                    for e in reversed(log))
    return MemoryStore(entities, hooks, store.saved_sessions), entries


def zoe_and_grak():
    """The two-entity campaign whose exact audit text is pinned."""
    zoe = pc("zoe", "Zoë", "Ann", first_seen=S1, links=(lnk("person-gone", "fears", S1),))
    grak = person("grak", "Grak", first_seen=S2, facts=(fct("2026-12-08_1900-f1", "Grak guards the bridge.", S2),))
    return [zoe, grak]


ZOE_PARTY = {"Bea": "Zoë"}


def campaign(tmp_path, entities, hooks=(), log=()):
    """A campaign folder holding the store as files; returns its path."""
    folder = tmp_path / "camp"
    write_store(folder, entities, hooks)
    for entry in log:
        write_log(folder, entry)
    return folder
