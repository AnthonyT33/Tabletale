"""Which sessions the Process tab shows and which one is selected, with no Qt and no I/O."""

NOT_PROCESSED = ("unended", "new", "partial")


def needs_work(status):
    return status in NOT_PROCESSED


def count_unprocessed(listing):
    return sum(1 for _, status in listing if needs_work(status))


def first_unprocessed(listing):
    """Index of the newest row that needs work, or -1."""
    return next((i for i, (_, status) in enumerate(listing) if needs_work(status)), -1)


def shown_indices(listing, selected, only):
    """Listing indexes of the rows on show; with the filter on, the selected row stays listed even if processed."""
    return [i for i, (_, status) in enumerate(listing) if not only or needs_work(status) or i == selected]


def selection_after_filter(listing, selected, only):
    """The selected index once the filter is switched on or off."""
    if only:
        return selected if 0 <= selected and needs_work(listing[selected][1]) else first_unprocessed(listing)
    return selected if selected >= 0 else (0 if listing else -1)


def selection_after_refresh(listing, before, kept, only):
    """The selected index after the listing was re-read; `before` are the old paths, `kept` the old selection's."""
    paths = [path for path, _ in listing]
    added = [i for i, path in enumerate(paths) if path not in before]
    if added and (not only or needs_work(listing[added[0]][1])):
        return added[0]
    if kept in paths:
        return paths.index(kept)
    if only:
        return first_unprocessed(listing)
    return 0 if paths else -1
