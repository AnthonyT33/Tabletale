"""What the review dialog shows and does, with no Qt: the audit's suggestions and merging two entries."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from core.handoff_files import campaign_party
from core.memory_audit import audit_memory, merge_direction
from core.memory_audit_files import REJECTED_FILE, read_rejected, reject
from core.memory_merge import MergeError, merge_entries, merged_store
from core.memory_paths import MemoryPathError
from core.memory_search import display
from core.memory_select import descriptor
from core.memory_store import (MEMORY_DIR, CampaignMemoryError, MemoryStore, load_log, load_store,
                               name_key)

MERGEABLE_KIND = "duplicate_entity"
NOTES_SHOWN = 10
_CONFIDENCE = {"high": "memory_review_high", "medium": "memory_review_medium", "low": "memory_review_low"}


@dataclass(frozen=True)
class ReviewRow:
    text: str
    confidence: str
    details: tuple
    mergeable: bool


@dataclass(frozen=True)
class Question:
    names: tuple
    keep: int
    preview: str
    warning: str


@dataclass(frozen=True)
class MemoryReviewState:
    title: str
    message: str = ""
    rows: tuple = ()
    rows_empty: str = ""
    hidden: int = 0
    notice: str = ""
    busy_note: str = ""
    first: tuple = ()
    first_selected: int = -1
    second: tuple = ()
    second_selected: int = -1
    manual_enabled: bool = False
    question: Question = None


def _say(key, **values):
    return MESSAGES["memory_review_" + key].format(**values)


def _name(entity):
    return display(entity.name, entity.id)


def _label(entity):
    return _say("entry", name=_name(entity), descriptor=descriptor(entity), count=len(entity.facts))


def _sorted(entities):
    return sorted(entities, key=lambda e: (_name(e).casefold(), e.id))


class MemoryReviewViewModel:
    """One campaign's review. Every id it acts on comes from the store it read, never from shown text."""

    def __init__(self, campaign_dir, *, app_dir, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self._app_dir = app_dir
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._notice = ""
        self._first = self._second = self._question = None
        self._keep = 0
        self._read()

    def state(self):
        title = _say("title", campaign=self.campaign_dir.name)
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return MemoryReviewState(title, message=self._message, busy_note=busy_note)
        firsts, seconds = self._firsts(), self._seconds()
        rows = tuple(self._row(p) for p in self._proposals)
        return MemoryReviewState(
            title, rows=rows, rows_empty="" if rows else _say("rows_empty"), hidden=self._hidden,
            notice="\n".join(dict.fromkeys(filter(None, (self._notice, *self._standing)))), busy_note=busy_note,
            first=tuple(_label(e) for e in firsts), first_selected=self._position(firsts, self._first),
            second=tuple(_label(e) for e in seconds), second_selected=self._position(seconds, self._second),
            manual_enabled=self._second is not None, question=self._asked())

    def job_ended(self):
        """Whether the next `tick` will read the memory again."""
        return self._busy and not self._is_busy()

    def tick(self):
        """Note whether a job is running; when one has ended, read what it saved."""
        was, self._busy = self._busy, bool(self._is_busy())
        if was and not self._busy:
            self._read()

    def dismiss(self, row):
        proposal = self._proposals[row]  # before `tick` can read a new list and shift the rows
        self.tick()
        if self._busy:
            return
        self._notice = ""
        try:
            reject(self.campaign_dir, proposal.id)
        except CampaignMemoryError as e:
            self._notice = _say("answers_unreadable", path=e.path)
        except (OSError, MemoryPathError):
            self._notice = _say("not_saved", folder=self.campaign_dir)
        else:
            self._proposals = tuple(p for p in self._proposals if p.id != proposal.id)
            self._hidden += 1

    def ask_merge(self, row):
        proposal = self._proposals[row]
        if proposal.kind == MERGEABLE_KIND:
            source, target = merge_direction(*(self._store.entities[i] for i in proposal.entities))
            self._ask(target.id, source.id)

    def pick_first(self, index):
        firsts = self._firsts()
        if not 0 <= index < len(firsts):
            return
        old, self._first = self._first, firsts[index].id
        if self._second is not None and (self._second == self._first
                                         or firsts[index].kind != self._store.entities[old].kind):
            self._second = None

    def pick_second(self, index):
        seconds = self._seconds()
        if 0 <= index < len(seconds):
            self._second = seconds[index].id

    def ask_manual(self):
        if self._second is not None:
            entities = self._store.entities
            source, target = merge_direction(entities[self._first], entities[self._second])
            self._ask(target.id, source.id)

    def keep(self, index):
        if self._question is not None and index in (0, 1):
            self._keep = index

    def cancel(self):
        self._question = None

    def confirm(self):
        asked = self._question
        self.tick()
        if self._busy:
            return
        if self._question is None:
            if asked is not None and not self._message:
                self._notice = _say("entry_gone")
            return
        self._notice = ""
        keep_id, drop_id = self._question[self._keep], self._question[1 - self._keep]
        entities = self._store.entities
        keep, drop = _name(entities[keep_id]), _name(entities[drop_id])
        try:
            backup = merge_entries(self.campaign_dir, keep_id, drop_id, self._now())
        except CampaignMemoryError as e:
            self._read()
            if not self._message:
                self._notice = _say("unreadable", path=e.path)
        except MergeError as e:
            self._failed(e)
        else:
            self._first = self._second = self._question = None
            self._read()
            self._notice = _say("merged", drop=drop, keep=keep, folder=backup)

    def _failed(self, error):
        if error.kind == "not_started":
            self._notice = _say("not_started", folder=self.campaign_dir)
            return
        self._question = None
        self._notice = (_say("unfinished", folder=error.backup) if error.kind == "unfinished"
                        else _say("entry_gone"))
        self._read()

    def _ask(self, target_id, source_id):
        self._notice = ""
        self._question = (target_id, source_id)
        self._keep = 0

    def _read(self):
        """The store, the audit and the standing notices, fresh from disk."""
        self._standing = []
        self._proposals, self._hidden = (), 0
        try:
            store, log = load_store(self.campaign_dir), load_log(self.campaign_dir)
        except CampaignMemoryError as e:
            self._message = _say("unreadable", path=e.path)
            self._store = MemoryStore({}, (), frozenset())
            self._first = self._second = self._question = None
            return
        self._message, self._store = "", store
        party = self._party()
        rejected, status = read_rejected(self.campaign_dir)
        if status == "unreadable":
            self._standing.append(_say("answers_unreadable",
                                       path=self.campaign_dir / MEMORY_DIR / REJECTED_FILE))
        audit = audit_memory(store, log, party, rejected=rejected)
        self._proposals, self._hidden = audit.proposals, audit.hidden
        self._forget_missing()

    def _party(self):
        try:
            return campaign_party(self._app_dir, self.campaign_dir)
        except (OSError, ValueError):
            self._standing.append(_say("players_unreadable"))
            return {}

    def _forget_missing(self):
        """Drop picks and a question that name an entry no longer there."""
        entities = self._store.entities
        if self._first not in entities:
            self._first = self._second = None
        if self._second not in entities or entities[self._second].kind != entities[self._first].kind:
            self._second = None
        if self._question is not None and not set(self._question) <= set(entities):
            self._question = None

    def _firsts(self):
        return _sorted(self._store.entities.values())

    def _seconds(self):
        if self._first is None:
            return []
        first = self._store.entities[self._first]
        return [e for e in self._firsts() if e.kind == first.kind and e.id != first.id]

    @staticmethod
    def _position(entities, entity_id):
        return next((i for i, e in enumerate(entities) if e.id == entity_id), -1)

    def _row(self, proposal):
        confidence = MESSAGES[_CONFIDENCE[proposal.confidence]]
        return ReviewRow(_say("row", confidence=confidence, text=proposal.reason), confidence,
                         self._details(proposal), proposal.kind == MERGEABLE_KIND)

    def _details(self, proposal):
        entities = self._store.entities
        lines = [_label(entities[i]) for i in proposal.entities if i in entities]
        notes = []
        for entity_id, fact_id in proposal.facts:
            notes += [_say("note", text=" ".join(f.text.split()), session=" ".join(f.session.split()))
                      for f in entities[entity_id].facts if f.id == fact_id]
        lines += notes[:NOTES_SHOWN]
        if len(notes) > NOTES_SHOWN:
            lines.append(_say("more", count=len(notes) - NOTES_SHOWN))
        return tuple(lines)

    def _asked(self):
        if self._question is None:
            return None
        pair = tuple(self._store.entities[i] for i in self._question)
        keep, drop = pair[self._keep], pair[1 - self._keep]
        preview = _say("preview", drop=_label(drop), keep=_label(keep), drop_name=_name(drop))
        return Question(tuple(_label(e) for e in pair), self._keep, preview, self._warning(pair, keep, drop))

    @staticmethod
    def _warning(pair, keep, drop):
        players = [" ".join(e.player.split()) for e in pair]
        if not all(players) or name_key(players[0]) == name_key(players[1]):
            return ""
        alone = MemoryStore({keep.id: keep, drop.id: drop}, (), frozenset())
        staying = merged_store(alone, (), keep.id, drop.id)[0].entities[keep.id].player
        return _say("players", first=players[0], second=players[1], player=" ".join(staying.split()))
