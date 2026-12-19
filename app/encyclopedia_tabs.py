"""The Campaign tab's categories: which rows each one lists, with and without a search, and its counts."""
from app.encyclopedia_pages import index_lines, result_lines, section
from app.messages import ENCYCLOPEDIA_GROUPS, MESSAGES

TABS = ("all", "person", "place", "faction", "item", "thread", "hook", "session")
_CATEGORIES = TABS[1:]


def _category(store, hit):
    return "hook" if hit.kind == "hook" else store.entities[hit.id].kind


def _index_rows(store, log):
    """Each group's index rows, by group."""
    rows, group = {}, None
    for line in index_lines(store, log):
        if line.kind == "heading":
            group = next(g for g in _CATEGORIES if ENCYCLOPEDIA_GROUPS[g] == line.text)
        elif group is not None:
            rows.setdefault(group, []).append(line)
    return rows


def _result_rows(store, hits):
    rows = {}
    for hit in hits:
        rows.setdefault(_category(store, hit), []).append(hit)
    return {group: result_lines(store, found) for group, found in rows.items()}


def _split_people(store, rows):
    party = [r for r in rows if store.entities[r.target.key].role == "pc"]
    others = [r for r in rows if store.entities[r.target.key].role != "pc"]
    return section(MESSAGES["encyclopedia_pcs"], party) + section(MESSAGES["encyclopedia_npcs"], others)


def tab_lines(store, log, tab, hits=None):
    """The entries list for `tab`: the whole index, or the search `hits` grouped by category."""
    if tab == "all" and hits is None:
        return index_lines(store, log)
    rows = _index_rows(store, log) if hits is None else _result_rows(store, hits)
    if tab == "all":
        lines = []
        for group in _CATEGORIES[:-1]:
            lines += section(ENCYCLOPEDIA_GROUPS[group], rows.get(group, []))
        return lines
    found = [] if tab == "session" and hits is not None else rows.get(tab, [])
    return _split_people(store, found) if tab == "person" else found


def tab_counts(store, log, hits=None):
    """The number of link rows each tab lists, in `TABS` order; All is the sum of the others."""
    counts = [sum(line.target is not None for line in tab_lines(store, log, tab, hits)) for tab in _CATEGORIES]
    return (sum(counts), *counts)


def tab_of(store, ref):
    """The tab a page's own row sits in, or None for the landing."""
    if ref.kind == "entity":
        return store.entities[ref.key].kind
    return {"hook": "hook", "session": "session", "briefing": "all"}.get(ref.kind)
