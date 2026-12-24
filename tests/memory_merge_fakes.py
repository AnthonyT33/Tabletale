"""The two-names-for-one-character campaign used by the merge tests, in memory and on disk."""
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from encyclopedia_fakes import write_log
from memory_map_fakes import lg, lnk
from memory_select_fakes import S1, S2, S3, ent, fct, hk, store, write_store

RANDY = "person-randy"
MOON = "person-moonshade-man"
GRAK = "person-grak"
MILL = "place-mill"
NOW = datetime(2026, 12, 23, 21, 0, 0)
LATER = datetime(2026, 12, 23, 22, 0, 0)

RANDY_TEXTS = tuple(f"Randy note {n}." for n in range(1, 14))
MOON_TEXTS = tuple(f"Lantern seller note {n}." for n in range(1, 7))


def randy():
    facts = tuple(fct(f"{S2}-f{n}", text, S2) for n, text in enumerate(RANDY_TEXTS, 1))
    return ent(RANDY, "Randy", role="pc", player="Nolan", first_seen=S2, facts=facts)


def moonshade():
    facts = tuple(fct(f"{S1}-f{n}", text, S1) for n, text in enumerate(MOON_TEXTS, 1))
    return ent(MOON, "Moonshade Man", first_seen=S1, facts=facts)


def entities():
    grak = ent(GRAK, "Grak", first_seen=S1, links=(lnk(RANDY, "fears", S1), lnk(MOON, "owes", S1)))
    mill = ent(MILL, "The Mill", first_seen=S2,
               facts=(fct(f"{S2}-f90", "Both met at the mill.", S2, known_by="characters",
                          characters=(RANDY, MOON)),))
    return [randy(), moonshade(), grak, mill]


def hooks():
    return (hk("hook-lantern", "Find the lantern.", about=(RANDY, MOON)),
            hk("hook-mill", "Search the mill.", about=(MOON, GRAK)))


def log():
    return (lg(S1, "They met.", created=(MOON, GRAK)),
            lg(S2, "At the mill.", created=(RANDY, MILL), updated=(GRAK,)),
            lg(S3, "Back again.", updated=(MOON, RANDY)))


def fixture_store():
    return store(entities(), hooks())


def colliding_entities():
    """As `entities()`, with a clashing fact id, a repeated fact, a fact only Moonshade knows and two summaries."""
    hero, other, grak, mill = entities()
    hero = replace(hero, summary="A thief from the north.")
    other = replace(other, summary="Sells lanterns.", facts=other.facts + (
        fct(f"{S2}-f1", "The lantern seller waved.", S2),
        fct("repeat-of-randy", "Randy note 2.", S2),
        fct(f"{S1}-f7", "Only the seller knows this.", S1, known_by="characters", characters=(MOON,))))
    return [hero, other, grak, mill]


def on_disk(root, ents=None, hook_rows=None, entries=None):
    """The campaign written under `<root>/camp`; returns that folder."""
    campaign = write_store(Path(root) / "camp", entities() if ents is None else ents,
                           hooks() if hook_rows is None else hook_rows)
    for entry in log() if entries is None else entries:
        write_log(campaign, entry)
    return campaign


def files_under(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}


def references(memory_store, entries=()):
    """Every entity id that a link, a fact's `characters`, a quest or a session log names."""
    found = []
    for entity in memory_store.entities.values():
        found += [link.to for link in entity.links]
        found += [c for fact in entity.facts for c in fact.characters]
    found += [i for hook in memory_store.hooks for i in hook.about]
    found += [i for entry in entries for i in (*entry.created, *entry.updated)]
    return found
