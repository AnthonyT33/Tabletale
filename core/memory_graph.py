"""Who is connected to whom, and in which session, over a loaded campaign memory store."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Neighbour:
    """A resolved link seen from one entity: `id` is the other entity, `direction` is "out" or "in"."""
    id: str
    relation: str
    session: str
    direction: str


@dataclass(frozen=True)
class Dangling:
    """A reference to an id that is not an entity: `kind` is "link" (source is an entity) or "hook"."""
    kind: str
    source: str
    target: str
    relation: str
    session: str


def _add(index, key, value):
    index.setdefault(key, set()).add(value)


def _sorted(index, key):
    return tuple(sorted(index.get(key, ())))


class LinkGraph:
    """Links, sessions and quests of a store (and optionally its log), indexed once; queries never raise."""

    def __init__(self, store, log=()):
        entities = store.entities
        self._out, self._in, self._sessions_of, self._entities_in, self._hooks_about = {}, {}, {}, {}, {}
        self._dangling = set()
        self._all_sessions = set(store.saved_sessions)

        def credit(entity_id, session):
            if session.strip():
                _add(self._sessions_of, entity_id, session)
                _add(self._entities_in, session, entity_id)
                self._all_sessions.add(session)

        for entity in entities.values():
            credit(entity.id, entity.first_seen)
            for fact in entity.facts:
                credit(entity.id, fact.session)
            for change in entity.alignment:
                credit(entity.id, change.session)
            for link in entity.links:
                relation = " ".join(link.relation.split())
                if not relation:
                    continue
                credit(entity.id, link.session)
                if link.to not in entities:
                    self._dangling.add(Dangling("link", entity.id, link.to, relation, link.session))
                    continue
                _add(self._out, entity.id, (link.to, relation, link.session))
                if link.to != entity.id:
                    _add(self._in, link.to, (entity.id, relation, link.session))
        for hook in store.hooks:
            for target in hook.about:
                if not target.strip():
                    continue
                if target in entities:
                    _add(self._hooks_about, target, hook.id)
                else:
                    self._dangling.add(Dangling("hook", hook.id, target, "", ""))
        for entry in log:
            if entry.session.strip():
                self._all_sessions.add(entry.session)
            for entity_id in (*entry.created, *entry.updated):
                if entity_id in entities:
                    credit(entity_id, entry.session)

    def neighbours(self, entity_id):
        """Resolved links in both directions, outgoing first, each ordered by the other id, relation, session."""
        return (tuple(Neighbour(o, r, s, "out") for o, r, s in _sorted(self._out, entity_id))
                + tuple(Neighbour(o, r, s, "in") for o, r, s in _sorted(self._in, entity_id)))

    def sessions_of(self, entity_id):
        return _sorted(self._sessions_of, entity_id)

    def entities_in(self, session):
        return _sorted(self._entities_in, session)

    def sessions(self):
        """Every session the store, the log or an entity mentions, oldest first."""
        return tuple(sorted(self._all_sessions))

    def hooks_about(self, entity_id):
        """Ids of the plot hooks of any status that are about the entity."""
        return _sorted(self._hooks_about, entity_id)

    def dangling(self):
        return tuple(sorted(self._dangling, key=lambda d: (d.source, d.target, d.kind, d.relation, d.session)))
