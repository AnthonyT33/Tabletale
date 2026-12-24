"""What the Rename or delete dialog shows and does, with no Qt: one entry's name and kind, and deleting it."""
from dataclasses import dataclass
from pathlib import Path

from app.add_entry_vm import cut_name
from app.messages import MESSAGES
from core.handoff_files import campaign_party
from core.memory_edit import (NAME_LIMIT, EditError, clean_fact, delete_entry, entry_names, old_name_rule,
                              own_characters, rename_entry)
from core.memory_names import plays_pairs
from core.memory_search import display
from core.memory_select import descriptor
from core.memory_store import ALIGNED_KINDS, CampaignMemoryError, load_store

KIND_KEYS = {"person": "kind_person", "place": "entry_place", "faction": "entry_faction", "item": "kind_item",
             "thread": "kind_thread"}


@dataclass(frozen=True)
class EntryState:
    title: str
    name: str = ""
    kind: str = ""
    name_length: str = ""
    name_over: bool = False
    keep_old: bool = True
    keep_note: str = ""
    old_note: str = ""
    loses: str = ""
    save_enabled: bool = False
    delete_enabled: bool = False
    dirty: bool = False
    message: str = ""
    busy_note: str = ""
    notice: str = ""
    question: str = ""


def _say(key, **values):
    return MESSAGES["memory_edit_" + key].format(**values)


class EntryViewModel:
    """One entry. `added_id` is its id once a change is saved; `deleted` once it is gone."""

    def __init__(self, campaign_dir, entity_id, *, app_dir, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self.entity_id = entity_id
        self.added_id, self.deleted = None, False
        self._app_dir = app_dir
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._store = self._entry = self._asked = None
        self._party, self._keep_old, self._notice = {}, True, ""
        self._message = self._read() or ("" if self._entry else _say("details_gone"))
        # the name and kind the box and the choice started from
        self._shown_name, self._shown_kind = ((self._entry.name, self._entry.kind) if self._entry
                                              else (entity_id, ""))
        self._name, self._kind = self._shown_name, self._shown_kind

    def state(self):
        title = _say("rename_title", name=display(self._shown_name, self.entity_id))
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return EntryState(title, message=self._message, busy_note=busy_note)
        name, renamed = self._saved_name(), self._renamed()
        count = len(name)
        over = renamed and count > NAME_LIMIT
        length = _say("length_over" if over else "length", count=count, limit=NAME_LIMIT, over=count - NAME_LIMIT)
        keep_note = old_note = ""
        if renamed and name:
            rule, old = old_name_rule(self._store, self._entry, name, self._party)
            if rule == "choice":
                keep_note = _say("keep_old_note", old=cut_name(old))
            elif rule:
                old_note = _say("old_" + rule, old=cut_name(old))
        question = ""
        if self._asked is not None:
            question = _say("entry_delete_question", name=cut_name(display(self._asked.name, self.entity_id)),
                            count=len(self._asked.facts))
        return EntryState(title, name=self._name, kind=self._kind, name_length=length, name_over=over,
                          keep_old=self._keep_old, keep_note=keep_note, old_note=old_note, loses=self._loses(),
                          save_enabled=self._ready() and not self._busy,
                          delete_enabled=not self._busy and not self.deleted, dirty=self._dirty(),
                          busy_note=busy_note, notice=self._notice, question=question)

    def edit_name(self, text):
        self._name, self._notice = text, ""

    def choose_kind(self, kind):
        self._kind, self._notice = kind, ""

    def choose_keep_old(self, keep):
        self._keep_old, self._notice = keep, ""

    def tick(self):
        """Note whether a job is running; when one has ended, read what it saved."""
        was, self._busy = self._busy, bool(self._is_busy())
        if was and not self._busy and not self._message:
            unreadable = self._read()
            if unreadable:
                self._notice = unreadable

    def save(self):
        """Write the name and kind; returns what a refusal is about: "name", "kind", "close" or None."""
        self.tick()
        if self._busy or not self._ready():
            return None
        self._notice = ""
        party = self._party_now()
        if party is None:
            return None
        try:
            rename_entry(self.campaign_dir, self.entity_id, self._shown_name, self._shown_kind, self._name,
                         self._kind, self._keep_old, party, self._now())
        except EditError as e:
            return self._failed(e)
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
            return None
        self.added_id = self.entity_id
        return None

    def delete(self):
        """Read the entry afresh and ask whether to delete it, unless it is a player character's."""
        self.tick()
        if self._busy or self._message or self.deleted:
            return
        self._notice = self._read()
        if self._notice:
            return
        entry = self._store.entities.get(self.entity_id)
        if entry is None:
            self._notice = _say("changed_entry_delete")
        elif own_characters(self._store, entry.id, self._party):
            self._notice = _say("player_delete")
        else:
            self._asked = entry

    def answer(self, yes):
        asked, self._asked = self._asked, None
        if asked is None or not yes:
            return
        self.tick()
        if self._busy:
            return
        party = self._party_now()
        if party is None:
            return
        try:
            delete_entry(self.campaign_dir, asked, party, self._now())
        except EditError as e:
            if e.kind == "changed":
                self._notice = _say("changed_entry_delete")
            elif e.kind == "player_character":
                self._notice = _say("player_delete")
            else:
                self._notice = _say("not_saved", folder=self.campaign_dir)
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
        else:
            self.deleted = True

    def _read(self):
        """The store and settings fresh from disk; returns the text for a memory that can't be read."""
        try:
            store = load_store(self.campaign_dir)
        except CampaignMemoryError as e:
            return _say("unreadable", path=e.path)
        self._store = store
        self._entry = store.entities.get(self.entity_id) or self._entry
        try:
            self._party = campaign_party(self._app_dir, self.campaign_dir)
        except (OSError, ValueError):
            self._party = {}
        return ""

    def _party_now(self):
        """Who plays whom as the settings say now, or None with the notice saying they can't be read."""
        try:
            return campaign_party(self._app_dir, self.campaign_dir)
        except (OSError, ValueError):
            self._notice = _say("rename_players_needed")
            return None

    def _renamed(self):
        return clean_fact(self._name) != clean_fact(self._shown_name)

    def _saved_name(self):
        """The name as it would be saved; one left as it was stays as it is."""
        if not self._renamed():
            return clean_fact(self._shown_name)
        return entry_names(self._name, (), plays_pairs(self._store.entities.values(), self._party))[0]

    def _dirty(self):
        unsaved = self.added_id is None and not self.deleted
        return unsaved and (self._renamed() or self._kind != self._shown_kind)

    def _ready(self):
        return not self._message and self._dirty() and bool(self._saved_name())

    def _loses(self):
        """What the chosen kind can't hold of what this entry has."""
        if self._kind == self._shown_kind:
            return ""
        lost = []
        if self._entry.alignment and self._kind not in ALIGNED_KINDS:
            lost.append(_say("loses_alignment"))
        if self._entry.voice and self._kind != "person":
            lost.append(_say("loses_voice"))
        return _say("kind_loses", kind=_say(KIND_KEYS[self._kind]), lost=", ".join(lost)) if lost else ""

    def _failed(self, error):
        if error.kind == "too_long":
            self._notice = _say("too_long_details", field="name", count=len(self._saved_name()), limit=NAME_LIMIT)
            return "name"
        if error.kind == "exists":
            entry = MESSAGES["encyclopedia_result_entity"].format(
                name=cut_name(display(error.entry.name, error.entry.id)), descriptor=descriptor(error.entry))
            self._notice = _say("rename_exists", typed=cut_name(error.typed), entry=entry)
            return "name"
        if error.kind == "player_character" and error.typed:
            self._notice = _say("name_is_player", typed=cut_name(error.typed))
            return "name"
        if error.kind == "player_character":
            self._notice = _say("player_kind")
            return "kind"
        if error.kind == "has_background":
            self._notice = _say("has_background")
            return "kind"
        if error.kind == "changed":
            self._notice = _say("changed_entry")
            return "close"
        self._notice = _say("not_saved", folder=self.campaign_dir)
        return None
