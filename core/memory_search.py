"""Keyword search over a campaign's entities, facts and plot hooks."""
from dataclasses import dataclass

from core.memory_select import tokens


@dataclass(frozen=True)
class Hit:
    """One match: `kind` is entity, fact or hook; `id` is the entity (the owner, for a fact) or the hook."""
    kind: str
    id: str
    fact: object = None


def display(text, fallback):
    """The text on one line, or `fallback` when it is blank."""
    return " ".join(text.split()) or fallback


def _matches(query, words):
    return all(any(word.startswith(q) for word in words) for q in query)


class SearchIndex:
    """Every searchable text of a store, tokenised once; `find` matches query words as word starts."""

    def __init__(self, store):
        entities = sorted(store.entities.values(), key=lambda e: (display(e.name, e.id).casefold(), e.id))
        self._entities = [
            (e.id, tokens(" ".join((e.name, *e.aliases, e.status, e.summary, e.background)))) for e in entities]
        self._facts = [(e.id, f, tokens(f.text)) for e in entities
                       for f in sorted(e.facts, key=lambda f: f.session)]
        hooks = sorted(store.hooks, key=lambda h: (display(h.seed, h.id).casefold(), h.id))
        self._hooks = [(h.id, tokens(f"{h.seed} {h.trigger}")) for h in hooks]

    def find(self, query):
        """Entity hits, then fact hits, then hook hits, each in display-name order; none for a wordless query."""
        words = tokens(query)
        if not words:
            return ()
        return (tuple(Hit("entity", i) for i, w in self._entities if _matches(words, w))
                + tuple(Hit("fact", i, f) for i, f, w in self._facts if _matches(words, w))
                + tuple(Hit("hook", i) for i, w in self._hooks if _matches(words, w)))
