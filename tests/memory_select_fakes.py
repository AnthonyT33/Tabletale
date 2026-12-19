"""Stores for the memory selector and the hand-off wiring: in-memory stores and the same data written to a campaign."""
from pathlib import Path

from core.memory_store import AlignmentChange, Entity, Fact, Hook, MemoryStore, entity_toml, hooks_toml

S1 = "2026-12-01_1900"
S2 = "2026-12-08_1900"
S3 = "2026-12-15_1900"
S4 = "2026-12-22_1900"
HEADING = "## Campaign memory so far"
ENTITY_HEADING = "### Mentioned in this session"
HOOK_HEADING = "### Quests afoot"
UNREADABLE = "(The campaign memory files couldn't be read, so they are left out this time.)"


def ent(entity_id, name, **fields):
    kind = entity_id.split("-")[0]
    if kind == "person":
        fields.setdefault("role", "npc")
    return Entity(id=entity_id, kind=kind, name=name, **fields)


def fct(fact_id, text, session=S1, **fields):
    return Fact(id=fact_id, text=text, session=session, **fields)


def hk(hook_id, seed, status="open", session=S1, updated=S1, trigger="", about=()):
    return Hook(id=hook_id, seed=seed, trigger=trigger, status=status, about=tuple(about),
                session=session, updated=updated)


def align(*pairs):
    return tuple(AlignmentChange(value, session) for value, session in pairs)


def store(entities=(), hooks=()):
    return MemoryStore({e.id: e for e in entities}, tuple(hooks), frozenset())


def write_store(campaign_dir, entities=(), hooks=()):
    """The same data as `store(...)`, written under `<campaign>/memory`; returns the campaign folder."""
    memory = Path(campaign_dir) / "memory"
    (memory / "entities").mkdir(parents=True, exist_ok=True)
    for entity in entities:
        (memory / "entities" / f"{entity.id}.toml").write_bytes(entity_toml(entity).encode("utf-8"))
    if hooks:
        (memory / "hooks.toml").write_bytes(hooks_toml(hooks).encode("utf-8"))
    return Path(campaign_dir)


def break_memory(campaign_dir):
    path = Path(campaign_dir) / "memory" / "entities" / "x.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[", encoding="utf-8")
    return path


def lord_vael():
    return ent("person-lord-vael", "Lord Vael", aliases=("the Baron",), status="alive",
               summary="Rules Thornwick.", first_seen=S1,
               facts=(fct("f1", "He hides a key."),))
