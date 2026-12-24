"""What the campaign encyclopedia shows and does, with no Qt: the index, the open page, search and Back."""
from dataclasses import dataclass

from app.encyclopedia_pages import NEW, page_for
from app.encyclopedia_tabs import TABS, tab_counts, tab_lines, tab_of
from app.messages import ENCYCLOPEDIA_GROUPS, MESSAGES
from core.memory_search import SearchIndex
from core.memory_select import tokens
from core.memory_store import CampaignMemoryError, load_log, load_store

HISTORY_LIMIT = 20
_NEVER = object()


@dataclass(frozen=True)
class EncyclopediaState:
    message: str = ""
    query: str = ""
    search_enabled: bool = False
    entries: tuple = ()
    entry_links: tuple = ()
    entry_alignments: tuple = ()
    entries_empty: str = ""
    title: str = ""
    lines: tuple = ()
    line_links: tuple = ()
    line_alignments: tuple = ()
    page_empty: str = ""
    back_enabled: bool = False
    tabs: tuple = ()
    tab_dimmed: tuple = ()
    tab: int = 0
    selected: int = -1
    new_enabled: bool = False
    review_enabled: bool = False


def _row(index, rows):
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(rows):
        raise ValueError("no such row")
    return rows[index]


class EncyclopediaViewModel:
    """Read-only view of one campaign's memory store, re-read on `load`."""

    def __init__(self, make_review=None):
        self._make_review = make_review
        self._loaded = _NEVER
        self._query = ""
        self._tab = 0
        self._reset(MESSAGES["encyclopedia_no_campaign"])

    def _reset(self, message):
        self._message = message
        self._store = self._log = self._index = None
        self._entries = []
        self._counts = ()
        self._entries_empty = ""
        self._ref = self._page = None
        self._history = []

    def state(self):
        if self._message:
            return EncyclopediaState(message=self._message, query=self._query)
        lines = self._page.lines if self._page else ()
        return EncyclopediaState(
            query=self._query, search_enabled=True,
            entries=tuple(e.text for e in self._entries),
            entry_links=tuple(e.target is not None for e in self._entries),
            entry_alignments=tuple(e.alignment for e in self._entries),
            entries_empty=self._entries_empty,
            title=self._page.title if self._page else "",
            lines=tuple(line.text for line in lines),
            line_links=tuple(line.target is not None for line in lines),
            line_alignments=tuple(line.alignment for line in lines),
            page_empty="" if self._page else MESSAGES["encyclopedia_pick"],
            back_enabled=bool(self._history),
            tabs=self._tab_labels(), tab_dimmed=tuple(i > 0 and n == 0 for i, n in enumerate(self._counts)),
            tab=self._tab, selected=self._selected(), new_enabled=bool(self._log),
            review_enabled=self._reviewable())

    def _reviewable(self):
        return self._make_review is not None and not self._message

    def open_review(self):
        """The review dialog's view-model for the loaded campaign, or None when there is nothing to review."""
        return self._make_review(self._loaded) if self._reviewable() else None

    def _tab_labels(self):
        names = (MESSAGES["encyclopedia_tab_all"], *(ENCYCLOPEDIA_GROUPS[t] for t in TABS[1:]))
        return tuple(MESSAGES["encyclopedia_tab"].format(name=name, count=count)
                     for name, count in zip(names, self._counts))

    def _selected(self):
        if self._ref is None:
            return -1
        return next((i for i, e in enumerate(self._entries) if e.target == self._ref), -1)

    def load(self, campaign_dir):
        """Read the campaign's store and log, keeping the query, tab, open page and Back history only for the
        same campaign."""
        same = campaign_dir == self._loaded
        keep_ref, keep_history = (self._ref, self._history) if same else (None, [])
        if not same:
            self._query, self._tab = "", 0
        self._loaded = campaign_dir
        if campaign_dir is None:
            self._reset(MESSAGES["encyclopedia_no_campaign"])
            return
        try:
            store, log = load_store(campaign_dir), load_log(campaign_dir)
        except CampaignMemoryError as e:
            self._reset(MESSAGES["encyclopedia_unreadable"].format(path=e.path))
            return
        if not store.entities and not store.hooks and not log:
            self._reset(MESSAGES["encyclopedia_empty"])
            return
        self._reset("")
        self._store, self._log, self._index = store, log, SearchIndex(store)
        self._history = [r for r in keep_history if page_for(store, log, r) is not None]
        self._show_entries()
        self._open(keep_ref)
        if self._page is None:
            self._open(NEW)

    def sync(self, campaign_dir):
        """Load `campaign_dir` unless it is already the one loaded; True when it loaded."""
        if campaign_dir == self._loaded:
            return False
        self.load(campaign_dir)
        return True

    def set_query(self, text):
        starts = not tokens(self._query) and bool(tokens(text))
        self._query = text
        if not self._message:
            if starts:
                self._tab = 0
            self._show_entries()

    def set_tab(self, index):
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(self._counts):
            raise ValueError("no such tab")
        self._tab = index
        self._show_entries()

    def open_entry(self, index):
        self._go(_row(index, self._entries).target)

    def open_new(self):
        if self._log:
            self._go(NEW)

    def follow(self, index):
        before = self._ref
        self._go(_row(index, self._page.lines if self._page else ()).target)
        if self._ref != before:
            self._reveal()

    def back(self):
        if self._history:
            self._open(self._history.pop())
            self._reveal()

    def _show_entries(self):
        words = bool(tokens(self._query))
        hits = self._index.find(self._query) if words else None
        self._entries = tab_lines(self._store, self._log, TABS[self._tab], hits)
        self._counts = tab_counts(self._store, self._log, hits)
        if words and not hits:
            self._entries_empty = MESSAGES["encyclopedia_no_results"]
        elif self._entries:
            self._entries_empty = ""
        else:
            self._entries_empty = MESSAGES["encyclopedia_no_results_tab" if words else "encyclopedia_tab_empty"]

    def _reveal(self):
        """Make the open page's row visible: clear the search, then change tab only if the row is still missing."""
        if self._ref is None or self._ref == NEW or self._selected() >= 0:
            return
        self._query = ""
        self._show_entries()
        if self._selected() < 0:
            self._tab = TABS.index(tab_of(self._store, self._ref))
            self._show_entries()

    def _open(self, ref):
        self._page = page_for(self._store, self._log, ref) if ref else None
        self._ref = ref if self._page else None

    def _go(self, target):
        if target is None or target == self._ref or page_for(self._store, self._log, target) is None:
            return
        if self._ref is not None:
            self._history = [*self._history, self._ref][-HISTORY_LIMIT:]
        self._open(target)
