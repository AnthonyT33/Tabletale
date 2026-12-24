"""What the Add an entry dialog shows and does, with no Qt: what is typed and adding it."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from core.handoff_files import campaign_party
from core.memory_edit import ENTRY_LIMITS, EditError, add_entry, clean_fact, entry_lengths, entry_names
from core.memory_search import display
from core.memory_select import descriptor
from core.memory_store import CampaignMemoryError, load_store, name_key

SHOWN_NAME_LIMIT = 60
FIELDS = ("name", "names", "summary")
_FIELD_LABELS = {"name": "entry_name", "names": "entry_names_field", "summary": "summary"}


@dataclass(frozen=True)
class AddEntryState:
    title: str
    kind: str = ""
    name: str = ""
    names: str = ""
    summary: str = ""
    name_length: str = ""
    names_length: str = ""
    summary_length: str = ""
    name_over: bool = False
    names_over: bool = False
    summary_over: bool = False
    add_enabled: bool = False
    dirty: bool = False
    message: str = ""
    busy_note: str = ""
    notice: str = ""


def _say(key, **values):
    return MESSAGES["memory_edit_" + key].format(**values)


def cut_name(text):
    """A name short enough to quote in a notice."""
    return text if len(text) <= SHOWN_NAME_LIMIT else text[:SHOWN_NAME_LIMIT - 1] + "…"


class AddEntryViewModel:
    """One new entry. `added_id` is its id once it is saved."""

    def __init__(self, campaign_dir, *, app_dir, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self.added_id = None
        self._app_dir = app_dir
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._kind = self._notice = self._message = ""
        self._typed = dict.fromkeys(FIELDS, "")
        try:
            load_store(self.campaign_dir)
        except CampaignMemoryError as e:
            self._message = _say("unreadable", path=e.path)

    def state(self):
        title = _say("entry_title", campaign=self.campaign_dir.name)
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return AddEntryState(title, message=self._message, busy_note=busy_note)
        lengths = {}
        for field, count, limit in self._lengths():
            over = count > limit
            lengths[f"{field}_over"] = over
            lengths[f"{field}_length"] = _say("length_over" if over else "length", count=count, limit=limit,
                                              over=count - limit)
        dirty = self.added_id is None and any(clean_fact(text) for text in self._typed.values())
        return AddEntryState(title, kind=self._kind, **self._typed, **lengths, dirty=dirty,
                             add_enabled=self._ready() and not self._busy, busy_note=busy_note, notice=self._notice)

    def choose_kind(self, kind):
        self._kind, self._notice = kind, ""

    def edit_name(self, text):
        self._edit("name", text)

    def edit_names(self, text):
        self._edit("names", text)

    def edit_summary(self, text):
        self._edit("summary", text)

    def tick(self):
        self._busy = bool(self._is_busy())

    def add(self):
        """Write the entry; returns the field a refusal is about, or None when it is about none."""
        self.tick()
        if self._busy or not self._ready():
            return None
        self._notice = ""
        try:
            party = campaign_party(self._app_dir, self.campaign_dir)
        except (OSError, ValueError):
            self._notice = _say("players_needed")
            return None
        try:
            self.added_id = add_entry(self.campaign_dir, self._kind, self._typed["name"], self._other_names(),
                                      self._typed["summary"], party, self._now())
        except EditError as e:
            return self._failed(e)
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
        return None

    def _edit(self, field, text):
        self._typed[field], self._notice = text, ""

    def _ready(self):
        return bool(self.added_id is None and self._kind and clean_fact(self._typed["name"]))

    def _other_names(self):
        return self._typed["names"].split(",")

    def _lengths(self):
        """`(field, length as it would be saved, limit)` for each box."""
        saved = entry_names(self._typed["name"], self._other_names())
        return zip(FIELDS, entry_lengths(*saved, clean_fact(self._typed["summary"])), ENTRY_LIMITS)

    def _failed(self, error):
        if error.kind == "too_long":
            field, count, limit = next(row for row in self._lengths() if row[1] > row[2])
            self._notice = _say("too_long_entry", field=_say(_FIELD_LABELS[field]), count=count, limit=limit)
            return field
        if error.kind in ("exists", "player_character"):
            entry = ""
            if error.entry is not None:
                entry = MESSAGES["encyclopedia_result_entity"].format(
                    name=cut_name(display(error.entry.name, error.entry.id)), descriptor=descriptor(error.entry))
            self._notice = _say(error.kind, typed=cut_name(error.typed), entry=entry)
            return "name" if name_key(error.typed) == name_key(clean_fact(self._typed["name"])) else "names"
        self._notice = _say("not_saved", folder=self.campaign_dir)
        return None
