"""What the Edit facts dialog shows and does, with no Qt: one entry's facts, and adding, changing and deleting."""
from dataclasses import dataclass
from pathlib import Path

from app.encyclopedia_pages import fact_text
from app.messages import MESSAGES
from core.memory_edit import FACT_LIMIT, EditError, add_fact, change_fact, clean_fact, delete_fact
from core.memory_search import display
from core.memory_store import CampaignMemoryError, load_store

_WHO = ("dm", "party", "characters")
QUOTED_LIMIT = 300


@dataclass(frozen=True)
class FactsState:
    title: str
    rows: tuple = ()
    selected: int = -1
    form: str = ""
    form_number: int = 0
    text: str = ""
    who: tuple = ()
    chosen: int = 0
    length: str = ""
    over: bool = False
    dirty: bool = False
    empty: str = ""
    message: str = ""
    busy_note: str = ""
    notice: str = ""
    question: str = ""


def _say(key, **values):
    return MESSAGES["memory_edit_" + key].format(**values)


class FactsViewModel:
    """One entry's facts. A change is checked against the fact as it was when its form or question opened."""

    def __init__(self, campaign_dir, entity_id, *, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self.entity_id = entity_id
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._store, self._facts, self._name = None, (), entity_id
        self._selected_id = None
        self._form = self._shown = self._question = None
        self._form_number = 0
        self._text, self._chosen, self._was_chosen = "", 0, 0
        self._notice = ""
        self._message = self._read()

    def state(self):
        title = _say("facts_title", name=self._name)
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return FactsState(title, message=self._message, busy_note=busy_note)
        rows = tuple(fact_text(self._store, f) for f in self._facts)
        question = "" if self._question is None else _say("delete_question", text=self._quoted(self._question))
        state = dict(rows=rows, selected=self._selected(), busy_note=busy_note, notice=self._notice,
                     question=question, empty="" if rows else _say("facts_empty", name=self._name))
        if self._form:
            count = len(clean_fact(self._text))
            over = count > FACT_LIMIT and clean_fact(self._text) != self._shown_text()
            length = _say("length_over" if over else "length", count=count, limit=FACT_LIMIT,
                          over=count - FACT_LIMIT)
            state.update(form=_say("form_" + self._form), form_number=self._form_number, text=self._text,
                         who=self._who(), chosen=self._chosen, length=length, over=over, dirty=self._dirty())
        return FactsState(title, **state)

    def select(self, index):
        if not self._form and 0 <= index < len(self._facts):
            self._selected_id = self._facts[index].id
            self._notice = ""

    def add(self):
        if not self._form and not self._message:
            self._open("add", None)

    def change(self):
        fact = self._fact(self._selected_id)
        if not self._form and fact is not None:
            self._open("change", fact)

    def edit(self, text):
        if self._form:
            self._text, self._notice = text, ""

    def choose_who(self, index):
        if self._form and 0 <= index < len(self._who()):
            self._chosen, self._notice = index, ""

    def cancel(self):
        self._form = self._shown = self._question = None
        self._notice = ""

    def tick(self):
        """Note whether a job is running; when one has ended, read what it saved."""
        was, self._busy = self._busy, bool(self._is_busy())
        if was and not self._busy and not self._message:
            unreadable = self._read()
            if unreadable:
                self._notice = unreadable

    def save(self):
        if not self._form:
            return
        self.tick()
        if self._busy:
            return
        self._notice = ""
        known_by = _WHO[self._chosen]
        try:
            if self._form == "add":
                add_fact(self.campaign_dir, self.entity_id, self._text, known_by, self._now())
            else:
                change_fact(self.campaign_dir, self.entity_id, self._shown, self._text, known_by, self._now())
        except EditError as e:
            self._failed(e.kind)
            return
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
            return
        added = self._form == "add"
        self._form = self._shown = None
        self._notice = self._read() or _say("saved")
        if added and self._facts:
            self._selected_id = self._facts[-1].id

    def delete(self):
        """Ask whether to delete the selected fact."""
        self.tick()
        fact = self._fact(self._selected_id)
        if not self._busy and not self._form and fact is not None:
            self._question, self._notice = fact, ""

    def answer(self, yes):
        fact, self._question = self._question, None
        if fact is None or not yes:
            return
        self.tick()
        if self._busy:
            return
        try:
            delete_fact(self.campaign_dir, self.entity_id, fact, self._now())
        except EditError as e:
            unreadable = self._read()
            self._notice = unreadable or (_say("changed_delete") if e.kind == "changed"
                                          else _say("not_saved", folder=self.campaign_dir))
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
        else:
            self._notice = self._read()

    def _open(self, form, fact):
        self._form, self._shown, self._question = form, fact, None
        self._form_number += 1
        self._text = fact.text if fact else ""
        self._chosen = self._was_chosen = _WHO.index(fact.known_by) if fact else 0
        self._notice = ""

    def _failed(self, kind):
        if kind == "changed":
            unreadable = self._read()
            self._follow_shown()
            self._notice = unreadable or _say("changed_fact")
        elif kind == "too_long":
            self._notice = _say("too_long_fact", count=len(clean_fact(self._text)), limit=FACT_LIMIT)
        elif kind == "duplicate_fact":
            self._notice = _say("duplicate")
        elif kind == "blank":
            self._notice = _say("blank")
        else:
            self._notice = _say("not_saved", folder=self.campaign_dir)

    def _follow_shown(self):
        """Compare the next save with the version now on disk, keeping what the owner typed or chose."""
        current = None if self._shown is None else self._fact(self._shown.id)
        if current is None:
            return
        if self._text == self._shown.text:  # left alone: saving it would put the old wording back
            self._text = current.text
            self._form_number += 1
        chosen = _WHO.index(current.known_by)
        if self._chosen == self._was_chosen or (_WHO[self._chosen] == "characters" and not current.characters):
            self._chosen = chosen
        self._shown, self._was_chosen = current, chosen

    def _shown_text(self):
        return clean_fact(self._shown.text) if self._shown else ""

    def _dirty(self):
        if self._form == "add":
            return bool(self._text)
        return self._text != self._shown.text or self._chosen != self._was_chosen

    def _who(self):
        who = (_say("who_dm"), _say("who_party"))
        if self._shown is None or self._shown.known_by != "characters":
            return who
        entities = self._store.entities
        names = [display(entities[i].name, i) for i in self._shown.characters if i in entities]
        return who + (_say("who_names", names=", ".join(names)) if names else _say("who_some"),)

    def _quoted(self, fact):
        text = " ".join(fact.text.split())
        return text[:QUOTED_LIMIT - 1] + "…" if len(text) > QUOTED_LIMIT else text

    def _fact(self, fact_id):
        return next((f for f in self._facts if f.id == fact_id), None)

    def _position(self, fact_id):
        return next((i for i, f in enumerate(self._facts) if f.id == fact_id), -1)

    def _selected(self):
        if self._form == "add":
            return -1
        return self._position(self._shown.id if self._form else self._selected_id)

    def _read(self):
        """The facts fresh from disk; when the memory can't be read they are left as they were and the text is
        returned. A selected fact that is gone passes the selection to whichever is now in its place."""
        try:
            store = load_store(self.campaign_dir)
        except CampaignMemoryError as e:
            return _say("unreadable", path=e.path)
        place = max(self._position(self._selected_id), 0)
        entity = store.entities.get(self.entity_id)
        self._store, self._facts = store, entity.facts if entity else ()
        if entity is not None:
            self._name = display(entity.name, entity.id)
        if self._fact(self._selected_id) is None:
            last = len(self._facts) - 1
            self._selected_id = self._facts[min(place, last)].id if self._facts else None
        return ""
