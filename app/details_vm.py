"""What the status and summary dialog shows and does, with no Qt: one entry's two texts and saving them."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from core.memory_edit import DETAIL_LIMIT, EditError, clean_fact, save_details
from core.memory_search import display
from core.memory_store import HAND_FIELDS, CampaignMemoryError, load_store


@dataclass(frozen=True)
class DetailsState:
    title: str
    status: str = ""
    summary: str = ""
    status_length: str = ""
    summary_length: str = ""
    status_over: bool = False
    summary_over: bool = False
    status_mark: str = ""
    summary_mark: str = ""
    status_saved: str = None
    summary_saved: str = None
    dirty: bool = False
    save_enabled: bool = False
    message: str = ""
    busy_note: str = ""
    notice: str = ""


def _say(key, **values):
    return MESSAGES["memory_edit_" + key].format(**values)


class DetailsViewModel:
    """One entry's status and summary. A save is checked against the texts the boxes were typed over."""

    def __init__(self, campaign_dir, entity_id, *, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self.entity_id = entity_id
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._name, self._entry, self._by_hand = entity_id, False, ()
        self._typed = dict.fromkeys(HAND_FIELDS, "")
        self._shown = dict.fromkeys(HAND_FIELDS, "")
        self._newer = dict.fromkeys(HAND_FIELDS)  # the saved text to show beside a refused box
        self._notice = ""
        self._message = self._read() or ("" if self._entry else _say("details_gone"))

    def state(self):
        title = _say("details_title", name=self._name)
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return DetailsState(title, message=self._message, busy_note=busy_note)
        dirty = self.first_unsaved() is not None
        state = dict(dirty=dirty, save_enabled=dirty and not self._busy, busy_note=busy_note, notice=self._notice)
        for field in HAND_FIELDS:
            count, unsaved = len(clean_fact(self._typed[field])), self._unsaved(field)
            over = unsaved and count > DETAIL_LIMIT
            length = _say("length_over" if over else "length", count=count, limit=DETAIL_LIMIT,
                          over=count - DETAIL_LIMIT)
            mark = _say("unsaved") if unsaved else _say("by_hand_mark") if field in self._by_hand else ""
            state.update({field: self._typed[field], f"{field}_length": length, f"{field}_over": over,
                          f"{field}_mark": mark, f"{field}_saved": self._newer[field]})
        return DetailsState(title, **state)

    def first_unsaved(self):
        """The first field whose box differs from the saved text, or None."""
        return next((f for f in HAND_FIELDS if self._unsaved(f)), None)

    def edit_status(self, text):
        self._edit("status", text)

    def edit_summary(self, text):
        self._edit("summary", text)

    def tick(self):
        """Note whether a job is running; when one has ended, read what it saved."""
        was, self._busy = self._busy, bool(self._is_busy())
        if was and not self._busy and not self._message:
            unreadable = self._read()
            if unreadable:
                self._notice = unreadable

    def save(self):
        """Write the texts that differ; returns the field the outcome is about, or None when nothing was tried."""
        self.tick()
        field = self.first_unsaved()
        if self._busy or field is None:
            return None
        self._notice = ""
        try:
            save_details(self.campaign_dir, self.entity_id, self._shown["status"], self._shown["summary"],
                         self._typed["status"], self._typed["summary"], self._now())
        except EditError as e:
            return self._failed(e.kind, field)
        except CampaignMemoryError as e:
            self._notice = _say("unreadable", path=e.path)
            return field
        self._newer = dict.fromkeys(HAND_FIELDS)
        self._notice = self._read() or _say("saved")
        return field

    def _edit(self, field, text):
        self._typed[field], self._notice = text, ""
        newer = self._newer[field]
        if newer is not None and clean_fact(text) == clean_fact(newer):
            self._newer[field] = None

    def _failed(self, kind, field):
        if kind == "changed":
            return self._show_newer(field)
        if kind == "too_long":
            field, count = next((f, len(clean_fact(self._typed[f]))) for f in HAND_FIELDS
                                if self._unsaved(f) and len(clean_fact(self._typed[f])) > DETAIL_LIMIT)
            self._notice = _say("too_long_details", field=field, count=count, limit=DETAIL_LIMIT)
        else:
            self._notice = _say("not_saved", folder=self.campaign_dir)
        return field

    def _show_newer(self, field):
        """Put the newer saved text beside each box typed over an older one; the next save may replace it."""
        typed_over = dict(self._shown)
        unreadable = self._read()
        if unreadable or not self._entry:
            self._notice = unreadable or _say("details_gone")
            return field
        stored = self._stored
        refused = [f for f in HAND_FIELDS if self._unsaved(f) and stored[f] != typed_over[f]]
        for name in refused:
            self._newer[name] = self._shown[name] = stored[name]
        if not refused:
            return field
        self._notice = _say("changed_details")
        return refused[0]

    def _unsaved(self, field):
        return clean_fact(self._typed[field]) != clean_fact(self._shown[field])

    def _read(self):
        """Read the entry afresh. A box left alone, or already saying what is saved, takes the saved text.

        When the memory can't be read or the entry is gone, nothing changes; the unreadable text is returned.
        """
        try:
            store = load_store(self.campaign_dir)
        except CampaignMemoryError as e:
            return _say("unreadable", path=e.path)
        entity = store.entities.get(self.entity_id)
        self._entry = entity is not None
        if entity is None:
            return ""
        self._name, self._by_hand = display(entity.name, entity.id), entity.by_hand
        self._stored = {field: getattr(entity, field) for field in HAND_FIELDS}
        for field, text in self._stored.items():
            if not self._unsaved(field) or clean_fact(self._typed[field]) == clean_fact(text):
                self._typed[field] = self._shown[field] = text
                self._newer[field] = None
        return ""
