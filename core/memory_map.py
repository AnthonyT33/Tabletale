"""The generated `memory/map.md`: a short, size-capped text of a campaign's memory for an AI to read."""
from pathlib import Path

from core.fileio import atomic_write_text
from core.memory_graph import LinkGraph
from core.memory_search import display
from core.memory_select import descriptor, open_hooks
from core.memory_store import MEMORY_DIR, load_log, load_store

MAP_FILE = "map.md"
MAP_VALUE_LIMIT = 120
MAP_LIST_LIMIT = 12
MAP_HEADING = "# Campaign memory map"
_INTRO = ("Made by the app from the files in this folder; it is rewritten from them, so don't edit it.",
          "Every entry starts with its id. An entity is in entities/<id>.toml, the quests are in "
          "hooks.toml and a session's log is log/<session>.toml.")


def _v(text):
    folded = " ".join(text.split())
    return folded[:MAP_VALUE_LIMIT - 1] + "…" if len(folded) > MAP_VALUE_LIMIT else folded


def _listed(items):
    shown = ", ".join(items[:MAP_LIST_LIMIT])
    extra = len(items) - MAP_LIST_LIMIT
    return f"{shown}, and {extra} more" if extra > 0 else shown


def _entity_block(entity, graph, dangling):
    eid = _v(entity.id)
    lines = [f"- {eid}: {display(_v(entity.name), eid)} ({descriptor(entity)})"]
    aliases = _v(", ".join(a for a in (" ".join(a.split()) for a in entity.aliases) if a))
    if aliases:
        lines.append(f"  - also called: {aliases}")
    for label, value in (("status", entity.status), ("summary", entity.summary)):
        if _v(value):
            lines.append(f"  - {label}: {_v(value)}")
    links = [(n.id, n.relation, n.session, False) for n in graph.neighbours(entity.id) if n.direction == "out"]
    links += [(d.target, d.relation, d.session, True) for d in dangling.get(entity.id, ())]
    links.sort(key=lambda t: t[:3])
    for target, relation, session, missing in links[:MAP_LIST_LIMIT]:
        when = f" ({_v(session)})" if _v(session) else ""
        lines.append(f"  - {_v(relation)} -> {_v(target)}{when}{' [missing]' if missing else ''}")
    if len(links) > MAP_LIST_LIMIT:
        lines.append(f"  - (and {len(links) - MAP_LIST_LIMIT} more links)")
    return "\n".join(lines)


def _entities(store, graph):
    dangling = {}
    for d in graph.dangling():
        if d.kind == "link":
            dangling.setdefault(d.source, []).append(d)
    ordered = sorted(store.entities.values(), key=lambda e: e.id)
    ordered.sort(key=lambda e: (bool(graph.sessions_of(e.id)), (graph.sessions_of(e.id) or ("",))[-1]),
                 reverse=True)
    return [_entity_block(e, graph, dangling) for e in ordered]


def _quest_block(store, hook):
    line = f"- {_v(hook.id)}: {display(_v(hook.seed), _v(hook.id))}"
    about = list(dict.fromkeys(a for a in hook.about if a.strip()))
    if about:
        items = [f"{_v(a)} [missing]" if a not in store.entities else _v(a) for a in about]
        line += f" (about: {_listed(items)})"
    return line


def _session_block(graph, session, summaries, logged):
    summary = _v(summaries.get(session, ""))
    if session not in logged:
        line = f"- {_v(session)} (not in the log)"
    else:
        line = f"- {_v(session)}: {summary}" if summary else f"- {_v(session)}"
    lines = [line]
    entries = [_v(e) for e in graph.entities_in(session)]
    if entries:
        lines.append(f"  - entries: {_listed(entries)}")
    return "\n".join(lines)


def _section(heading, blocks, budget):
    lines = [heading, ""]
    if not blocks:
        return lines + ["- (none)"]
    spent, kept = 0, 0
    for block in blocks:
        spent += len(block) + 1
        if spent > budget:
            break
        kept += 1
    lines += blocks[:kept]
    if kept < len(blocks):
        lines.append(f"- ({len(blocks) - kept} older ones left out to keep this map short.)")
    return lines


def memory_map(store, log=(), *, entity_budget=24000, hook_budget=8000, session_budget=8000):
    """The map text: counts, then entities, open quests and sessions, newest first, each within its budget."""
    graph = LinkGraph(store, log)
    sessions = graph.sessions()
    quests = open_hooks(store)
    summaries = {e.session: e.summary for e in log}
    logged = set(store.saved_sessions) | set(summaries)
    counts = (f"Entities: {len(store.entities)}. Open quests: {len(quests)} of {len(store.hooks)}. "
              f"Sessions: {len(sessions)}.")
    sections = [
        _section("## Entities", _entities(store, graph), entity_budget),
        _section("## Quests afoot", [_quest_block(store, h) for h in quests], hook_budget),
        _section("## Sessions", [_session_block(graph, s, summaries, logged) for s in reversed(sessions)],
                 session_budget),
    ]
    lines = [MAP_HEADING, "", *_INTRO, counts]
    for part in sections:
        lines += ["", *part]
    return "\n".join(lines) + "\n"


def write_memory_map(campaign_dir):
    """Write `<campaign>/memory/map.md` from the campaign's memory; None (nothing created) without a memory folder."""
    memory = Path(campaign_dir) / MEMORY_DIR
    if not memory.exists():
        return None
    text = memory_map(load_store(campaign_dir), load_log(campaign_dir))
    path = memory / MAP_FILE
    atomic_write_text(path, text)
    return path
