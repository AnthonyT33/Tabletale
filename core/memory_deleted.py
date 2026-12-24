"""Entries the owner deleted: setting them apart from the rest, and the names no later notes may add again."""
from dataclasses import replace

from core.memory_names import bare_name, name_key, resolve


def split_deleted(entities, hooks):
    """`(entities, hooks, deleted)`: the live entries and quests, with nothing in them referring to a deleted one."""
    deleted = {i: e for i, e in entities.items() if e.deleted}
    if not deleted:
        return entities, hooks, deleted
    live = {i: replace(e, links=tuple(link for link in e.links if link.to not in deleted),
                       facts=tuple(_without(f, deleted) for f in e.facts))
            for i, e in entities.items() if i not in deleted}
    hooks = tuple(replace(h, about=tuple(i for i in h.about if i not in deleted)) for h in hooks)
    return live, hooks, deleted


def _without(fact, deleted):
    left = tuple(i for i in fact.characters if i not in deleted)
    if left == fact.characters:
        return fact
    # nobody left to know it: it goes to the private default, never to the party
    return replace(fact, characters=left, known_by="characters" if left else "dm")


class Blocked:
    """What a save must not add again: `ref in blocked` for a deleted id, or a deleted name nobody else answers to.

    `entities` is read at each question, so entries the save creates count; `characters` are never blocked.
    """

    def __init__(self, deleted, entities, plays, characters):
        self._ids = frozenset(deleted)
        self._entities, self._plays = entities, plays
        names = {name_key(bare_name(n, plays)) for e in deleted.values() for n in (e.name, *e.aliases)}
        self._names = names - {"", *map(name_key, characters)}

    def __contains__(self, ref):
        if not isinstance(ref, str):
            return False
        if ref in self._ids:
            return True
        return (name_key(bare_name(ref, self._plays)) in self._names
                and not resolve(self._entities, ref, self._plays))
