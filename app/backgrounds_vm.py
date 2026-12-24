"""What the Character backgrounds dialog shows and does, with no Qt: who is listed, drafts and saving."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from core.game_master import is_gm_title
from core.handoff_files import campaign_party
from core.memory_edit import BACKGROUND_LIMIT, EditError, clean_background, find_character, save_background
from core.memory_search import display
from core.memory_store import CampaignMemoryError, load_store, name_key


@dataclass(frozen=True)
class BackgroundsState:
    title: str
    rows: tuple = ()
    selected: int = -1
    name: str = ""
    text: str = ""
    length: str = ""
    over: bool = False
    unsaved: bool = False
    dirty: bool = False
    players_note: str = ""
    empty: str = ""
    message: str = ""
    busy_note: str = ""
    notice: str = ""
    compare: bool = False
    saved_version: str = ""
    save_enabled: bool = False


@dataclass(frozen=True)
class _Row:
    key: tuple
    label: str
    character: str
    player: str
    entity_id: str
    stored: str


def _say(key, **values):
    return MESSAGES["memory_edit_" + key].format(**values)


def _row(key, character, player, entity):
    name, player_name = display(character, ""), display(player, "")
    label = _say("row", character=name, player=player_name) if player_name else name
    return _Row(key, label, character, player, entity.id if entity else None, entity.background if entity else "")


def _rows(store, party):
    """The campaign's player characters in settings order, then the other stored ones; each entry once."""
    rows, seen, used = [], set(), set()
    for player, character in party.items():
        key = name_key(character)
        if not key or key in seen or is_gm_title(character):
            continue
        seen.add(key)
        entity = find_character(store, character)
        if entity is not None:
            if entity.id in used:
                continue
            used.add(entity.id)
        rows.append(_row(("character", key), character, player, entity))
    others = [e for e in store.entities.values()
              if e.kind == "person" and e.id not in used
              and (e.background.strip() or (e.role == "pc" and not is_gm_title(e.name)))]
    others.sort(key=lambda e: (display(e.name, e.id).casefold(), e.id))
    return tuple(rows + [_row(("entry", e.id), display(e.name, e.id), e.player, e) for e in others])


class BackgroundsViewModel:
    """One campaign's backgrounds. Typed text stays a draft until `save` writes it."""

    def __init__(self, campaign_dir, *, app_dir, busy, now):
        self.campaign_dir = Path(campaign_dir)
        self._app_dir = app_dir
        self._is_busy = busy
        self._now = now
        self._busy = bool(busy())
        self._rows, self._selected = (), -1
        self._drafts = {}  # row key: (typed text, the stored background it was typed over)
        self._notice = self._message = self._players_note = ""
        self._compare = False
        unreadable = self._read()
        if unreadable:
            self._message = unreadable

    def state(self):
        title = _say("backgrounds_title", campaign=self.campaign_dir.name)
        busy_note = _say("busy") if self._busy else ""
        if self._message:
            return BackgroundsState(title, message=self._message, busy_note=busy_note)
        dirty = any(self._unsaved(row.key) for row in self._rows)
        labels = tuple(_say("row_unsaved", row=r.label) if self._unsaved(r.key) else r.label for r in self._rows)
        state = dict(rows=labels, selected=self._selected, players_note=self._players_note, dirty=dirty,
                     empty="" if self._rows or self._players_note else _say("no_characters"),
                     busy_note=busy_note, notice=self._notice, save_enabled=dirty and not self._busy)
        row = self._current()
        if row is not None:
            text = self._drafts[row.key][0] if row.key in self._drafts else row.stored
            count, unsaved = len(clean_background(text)), self._unsaved(row.key)
            over = unsaved and count > BACKGROUND_LIMIT
            length = _say("length_over" if over else "length", count=count, limit=BACKGROUND_LIMIT,
                          over=count - BACKGROUND_LIMIT)
            state.update(name=row.label, text=text, length=length, over=over, unsaved=unsaved,
                         compare=self._compare, saved_version=row.stored if self._compare else "")
        return BackgroundsState(title, **state)

    def select(self, index):
        if 0 <= index < len(self._rows) and index != self._selected:
            self._selected = index
            self._notice, self._compare = "", False

    def edit(self, text):
        row = self._current()
        if row is None:
            return
        base = self._drafts[row.key][1] if row.key in self._drafts else row.stored
        if text == base:
            self._drafts.pop(row.key, None)
        else:
            self._drafts[row.key] = (text, base)
        self._notice = ""

    def tick(self):
        """Note whether a job is running; when one has ended, read what it saved."""
        was, self._busy = self._busy, bool(self._is_busy())
        if was and not self._busy and not self._message:
            unreadable = self._read()
            if unreadable:
                self._notice = unreadable

    def save(self):
        """Write every changed draft, stopping at the first that fails and showing it."""
        self.tick()
        if self._busy:
            return
        self._notice, self._compare = "", False
        saved = False
        for row in [r for r in self._rows if self._unsaved(r.key)]:
            text, base = self._drafts[row.key]
            try:
                save_background(self.campaign_dir, row.character, row.player, text, base, self._now(),
                                entity_id=row.entity_id)
            except EditError as e:
                self._failed(row.key, e.kind)
                return
            except CampaignMemoryError as e:
                self._show(row.key)
                self._notice = _say("unreadable", path=e.path)
                return
            del self._drafts[row.key]
            saved = True
        unreadable = self._read()
        self._notice = unreadable or (_say("saved") if saved else "")

    def _failed(self, key, kind):
        unreadable = self._read()
        self._show(key)
        text = self._drafts[key][0]
        if kind == "too_long":
            self._notice = _say("too_long_background", count=len(clean_background(text)), limit=BACKGROUND_LIMIT)
        elif kind == "changed":
            row = self._current()
            if row is not None and row.key == key:
                self._drafts[key] = (text, row.stored)
                self._compare = True
            self._notice = unreadable or _say("changed_background")
        else:
            self._notice = _say("not_saved", folder=self.campaign_dir)

    def _show(self, key):
        self._selected = next((i for i, r in enumerate(self._rows) if r.key == key), self._selected)

    def _current(self):
        return self._rows[self._selected] if 0 <= self._selected < len(self._rows) else None

    def _unsaved(self, key):
        if key not in self._drafts:
            return False
        text, base = self._drafts[key]
        return clean_background(text) != clean_background(base)

    def _party(self):
        try:
            party = campaign_party(self._app_dir, self.campaign_dir)
        except (OSError, ValueError):
            self._players_note = _say("players_unreadable")
            return {}
        self._players_note = ""
        return party

    def _read(self):
        """The list fresh from disk; when the memory can't be read it is left as it was and the text is returned."""
        try:
            store = load_store(self.campaign_dir)
        except CampaignMemoryError as e:
            return _say("unreadable", path=e.path)
        shown = self._current()
        self._rows = _rows(store, self._party())
        self._drafts = {key: draft for key, draft in self._drafts.items() if self._unsaved(key)}
        self._selected = min(max(self._selected, 0), len(self._rows) - 1)
        if shown is not None:
            self._show(shown.key)
        return ""
