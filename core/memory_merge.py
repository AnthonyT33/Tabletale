"""Merging two entries of the campaign memory: what changes in the store, and writing it."""
from dataclasses import replace

from core.memory_backup import back_up_memory
from core.memory_paths import MemoryPathError, check_memory_file, remove_memory_file, write_memory_file
from core.memory_store import (HAND_FIELDS, MemoryStore, entity_toml, hooks_toml, load_log, load_store,
                               log_toml, name_key, unheld)


class MergeError(Exception):
    """A merge that was refused or stopped; `kind` says which, and `backup` is the copy of an unfinished one."""

    def __init__(self, kind, backup=None):
        super().__init__(kind)
        self.kind = kind
        self.backup = backup


def _renamed(ids, keep_id, drop_id):
    if drop_id not in ids:
        return ids
    return tuple(dict.fromkeys(keep_id if i == drop_id else i for i in ids))


def _relation(link):
    return link.to, name_key(link.relation)


def _links(links, keep_id, drop_id):
    """Links to the dropped entry turned to the kept one, unless that only repeats a link already there."""
    seen = {_relation(link) for link in links if link.to != drop_id}
    out = []
    for link in links:
        if link.to == drop_id:
            link = replace(link, to=keep_id)
            if _relation(link) in seen:
                continue
            seen.add(_relation(link))
        out.append(link)
    return tuple(out)


def _joined_links(keep, drop):
    """Both entries' links, without those between or back to the two, and without repeats."""
    pair = {keep.id, drop.id}
    out = [link for link in keep.links if link.to not in pair]
    seen = {_relation(link) for link in out}
    for link in drop.links:
        if link.to not in pair and _relation(link) not in seen:
            seen.add(_relation(link))
            out.append(link)
    return tuple(out)


def _joined_facts(keep, drop):
    """Both entries' facts; one equal in all but its id is left out, and a clashing id is numbered."""
    facts = list(keep.facts)
    taken = {f.id for f in facts}
    for fact in drop.facts:
        if any(replace(fact, id=other.id) == other for other in facts):
            continue
        new_id, number = fact.id, 2
        while new_id in taken:
            new_id, number = f"{fact.id}-{number}", number + 1
        taken.add(new_id)
        facts.append(replace(fact, id=new_id))
    return tuple(facts)


def _aliases(keep, drop):
    seen = {name_key(keep.name)}
    out = []
    for alias in (*keep.aliases, drop.name, *drop.aliases):
        key = name_key(alias)
        if key and key not in seen:
            seen.add(key)
            out.append(alias)
    return tuple(out)


def _summary(keep, drop):
    if name_key(drop.summary) in name_key(keep.summary):
        return keep.summary
    return f"{keep.summary} {drop.summary}" if keep.summary.strip() else drop.summary


def _status(keep, drop):
    """`(text, by_hand)`: a status written by hand wins over the AI's; otherwise the kept one unless blank."""
    by_drop = "status" in drop.by_hand and "status" not in keep.by_hand
    source = drop if by_drop or not keep.status.strip() else keep
    return source.status, "status" in source.by_hand


def _background(keep, drop):
    if name_key(drop.background) in name_key(keep.background):
        return keep.background
    return f"{keep.background}\n\n{drop.background}" if keep.background.strip() else drop.background


def _joined(keep, drop):
    """The one entry left after `drop` is merged into `keep`."""
    by_role = sorted((keep, drop), key=lambda e: e.role != "pc")
    alignment = {a.session: a for a in (*drop.alignment, *keep.alignment)}
    facts = _joined_facts(keep, drop)
    status, status_by_hand = _status(keep, drop)
    marked = {"status": status_by_hand, "summary": "summary" in keep.by_hand + drop.by_hand}
    return replace(
        keep,
        aliases=_aliases(keep, drop),
        role="pc" if "pc" in (keep.role, drop.role) else keep.role,
        player=next((e.player for e in by_role if e.player.strip()), keep.player),
        voice=keep.voice if keep.voice.strip() else drop.voice,
        status=status,
        summary=_summary(keep, drop),
        first_seen=min((s for s in (keep.first_seen, drop.first_seen) if s.strip()), default=keep.first_seen),
        alignment=tuple(alignment[session] for session in sorted(alignment)),
        facts=facts,
        links=_joined_links(keep, drop),
        background=_background(keep, drop),
        removed_facts=unheld((*keep.removed_facts, *drop.removed_facts), facts),
        by_hand=tuple(f for f in HAND_FIELDS if marked[f]))


def _merged_log(log, keep_id, drop_id):
    """The entries with the kept entry `created` in its earliest such session only, never also `updated`."""
    out, born = [], False
    for entry in log:
        created = _renamed(entry.created, keep_id, drop_id)
        updated = _renamed(entry.updated, keep_id, drop_id)
        if keep_id in created:
            updated = tuple(i for i in updated if i != keep_id)
            if born:
                created = tuple(i for i in created if i != keep_id)
                updated += (keep_id,)
            born = True
        out.append(replace(entry, created=created, updated=updated))
    return tuple(out)


def merged_store(store, log, keep_id, drop_id):
    """`(store, log)` as they are once `drop_id` is part of `keep_id`; nothing is changed or written."""
    entities = {}
    for entity_id, entity in store.entities.items():
        facts = tuple(replace(f, characters=_renamed(f.characters, keep_id, drop_id)) for f in entity.facts)
        entities[entity_id] = replace(entity, links=_links(entity.links, keep_id, drop_id), facts=facts)
    drop = entities.pop(drop_id)
    entities[keep_id] = _joined(entities[keep_id], drop)
    hooks = tuple(replace(h, about=_renamed(h.about, keep_id, drop_id)) for h in store.hooks)
    return MemoryStore(entities, hooks, store.saved_sessions), _merged_log(log, keep_id, drop_id)


def _log_text(e):
    return log_toml(e.session, e.saved_at, e.in_world_date, e.summary, e.created, e.updated, e.facts, e.hooks,
                    e.rejected)


def _changed_files(store, log, keep_id, drop_id):
    """`(parts, text)` for every file the merge rewrites, the kept entry first."""
    merged, merged_log = merged_store(store, log, keep_id, drop_id)
    ids = sorted(merged.entities, key=lambda i: (i != keep_id, i))
    files = [(("entities", f"{i}.toml"), entity_toml(merged.entities[i]))
             for i in ids if merged.entities[i] != store.entities[i]]
    if merged.hooks != store.hooks:
        files.append((("hooks.toml",), hooks_toml(merged.hooks)))
    files += [(("log", f"{new.session}.toml"), _log_text(new))
              for old, new in zip(log, merged_log) if new != old]
    return files


def merge_entries(campaign_dir, keep_id, drop_id, now):
    """Merge `drop_id` into `keep_id` on disk and return the folder holding the copy made first.

    The dropped entry's file goes last, so a merge cut off anywhere loses nothing and the same merge again
    finishes it. Raises MergeError, or CampaignMemoryError when the memory can't be read.
    """
    store, log = load_store(campaign_dir), load_log(campaign_dir)
    if keep_id == drop_id:
        raise MergeError("same_entry")
    if keep_id not in store.entities or drop_id not in store.entities:
        raise MergeError("entry_missing")
    if store.entities[keep_id].kind != store.entities[drop_id].kind:
        raise MergeError("different_kinds")
    files = _changed_files(store, log, keep_id, drop_id)
    dropped = ("entities", f"{drop_id}.toml")
    try:
        for parts in (*(parts for parts, _ in files), dropped):
            check_memory_file(campaign_dir, parts)
        backup = back_up_memory(campaign_dir, "merge", now)
    except (OSError, MemoryPathError) as e:
        raise MergeError("not_started") from e
    try:
        for parts, text in files:
            write_memory_file(campaign_dir, parts, text)
        remove_memory_file(campaign_dir, dropped)
    except (OSError, MemoryPathError) as e:
        raise MergeError("unfinished", backup) from e
    return backup
