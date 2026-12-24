"""The encyclopedia's index, pages and search results as lines of plain text, each with an optional link target."""
from dataclasses import dataclass

from app.messages import ALIGNMENT_NAMES, ENCYCLOPEDIA_GROUPS, HOOK_STATUS_NAMES, MESSAGES
from core.memory_search import display
from core.memory_select import descriptor, fact_parts, open_hooks
from core.memory_store import ALIGNED_KINDS, KINDS, current_alignment

BRIEFING_SESSIONS = 3


@dataclass(frozen=True)
class PageRef:
    kind: str
    key: str


BRIEFING = PageRef("briefing", "")
NEW = PageRef("new", "")


@dataclass(frozen=True)
class Line:
    text: str
    target: PageRef = None
    alignment: str = ""
    kind: str = ""


@dataclass(frozen=True)
class Page:
    title: str
    lines: tuple


def _fold(value):
    return " ".join(value.split())


def _say(key, **values):
    return MESSAGES[key].format(**values)


def _name(entity):
    return display(entity.name, entity.id)


def _seed(hook):
    return display(hook.seed, hook.id)


def _sorted_entities(store):
    return sorted(store.entities.values(), key=lambda e: (_name(e).casefold(), e.id))


def _sorted_hooks(store):
    return sorted(store.hooks, key=lambda h: (_seed(h).casefold(), h.id))


def _entity_line(entity, text=None):
    """An entity's entry; one with an alignment ends in its word and carries the alignment."""
    text = _name(entity) if text is None else text
    alignment = current_alignment(entity)
    if alignment is None:
        return Line(text, PageRef("entity", entity.id))
    return Line(_say("encyclopedia_aligned_entry", entry=text, alignment=ALIGNMENT_NAMES[alignment]),
                PageRef("entity", entity.id), alignment)


def _hook_line(hook):
    return Line(_say("encyclopedia_hook_entry", seed=_seed(hook), status=HOOK_STATUS_NAMES[hook.status]),
                PageRef("hook", hook.id))


def _session_line(entry):
    summary = _fold(entry.summary)
    text = _say("encyclopedia_session_entry", session=entry.session, summary=summary) if summary \
        else entry.session
    return Line(text, PageRef("session", entry.session))


def section(heading, lines):
    return [Line(heading, kind="heading"), *lines] if lines else []


def _text_line(key, name, value, target=None):
    folded = _fold(value)
    return [Line(_say(key, **{name: folded}), target)] if folded else []


def _detail_lines(entity, field):
    """The Status or Summary line, saying so when the owner wrote it."""
    lines = _text_line(f"encyclopedia_{field}", field, getattr(entity, field))
    if field in entity.by_hand:
        lines = [Line(_say("memory_edit_by_hand", text=line.text)) for line in lines]
    return lines


def _session_target(session, log):
    return PageRef("session", session) if any(e.session == session for e in log) else None


def index_lines(store, log):
    """The list on the left: a heading per non-empty group, then its entries."""
    lines = [Line(MESSAGES["encyclopedia_briefing_entry"], BRIEFING)] if log else []
    for kind in KINDS:
        entries = [_entity_line(e) for e in _sorted_entities(store) if e.kind == kind]
        lines += section(ENCYCLOPEDIA_GROUPS[kind], entries)
    lines += section(ENCYCLOPEDIA_GROUPS["hook"], [_hook_line(h) for h in _sorted_hooks(store)])
    lines += section(ENCYCLOPEDIA_GROUPS["session"], [_session_line(e) for e in reversed(log)])
    return lines


def _alignment_lines(entity, log):
    if not entity.alignment:
        return []
    current = current_alignment(entity)
    lines = [Line(_say("encyclopedia_alignment_now", alignment=ALIGNMENT_NAMES[current]), alignment=current)]
    changes = []
    for change in sorted(entity.alignment, key=lambda a: a.session):
        word, session = ALIGNMENT_NAMES[change.value], _fold(change.session)
        text = _say("encyclopedia_alignment_change", alignment=word, session=session) if session else word
        changes.append(Line(text, _session_target(change.session, log), change.value))
    return lines + section(MESSAGES["encyclopedia_alignment_history"], changes)


def _background_lines(entity):
    paragraphs = [Line(folded) for folded in map(_fold, entity.background.splitlines()) if folded]
    return section(MESSAGES["memory_edit_page_background"], paragraphs)


def fact_text(store, fact):
    """A fact as its page lists it: the words, then who knows it and the rest."""
    return _say("encyclopedia_fact", text=_fold(fact.text), parts=", ".join(fact_parts(store, fact)))


def _fact_lines(store, entity, log):
    lines = []
    for fact in sorted(entity.facts, key=lambda f: f.session):
        text = _fold(fact.text)
        if not text:
            continue
        lines.append(Line(fact_text(store, fact), _session_target(fact.session, log)))
        lines += _text_line("encyclopedia_contradicts", "text", fact.contradicts)
    return section(MESSAGES["encyclopedia_facts"], lines)


def _connection_lines(store, entity):
    outgoing, incoming = [], []
    for link in entity.links:
        other = store.entities.get(link.to)
        relation = _fold(link.relation)
        if other is not None and relation:
            outgoing.append(Line(_say("encyclopedia_link", source=_name(entity), relation=relation,
                                      target=_name(other)), PageRef("entity", other.id)))
    for other in _sorted_entities(store):
        if other.id == entity.id:
            continue
        for link in other.links:
            relation = _fold(link.relation)
            if link.to == entity.id and relation:
                incoming.append(Line(_say("encyclopedia_link", source=_name(other), relation=relation,
                                          target=_name(entity)), PageRef("entity", other.id)))
    return section(MESSAGES["encyclopedia_links"], outgoing) + section(MESSAGES["encyclopedia_linked_from"],
                                                                         incoming)


def _entity_page(store, log, entity):
    lines = [Line(_say("encyclopedia_kind", descriptor=descriptor(entity)))]
    aliases = ", ".join(a for a in (_fold(a) for a in entity.aliases) if a)
    lines += _text_line("encyclopedia_aliases", "aliases", aliases)
    lines += _detail_lines(entity, "status")
    lines += _detail_lines(entity, "summary")
    lines += _background_lines(entity)
    lines += _text_line("encyclopedia_first_seen", "session", entity.first_seen,
                        _session_target(entity.first_seen, log))
    lines += _alignment_lines(entity, log)
    lines += _fact_lines(store, entity, log)
    lines += _connection_lines(store, entity)
    lines += section(ENCYCLOPEDIA_GROUPS["hook"],
                      [_hook_line(h) for h in _sorted_hooks(store) if entity.id in h.about])
    lines += section(ENCYCLOPEDIA_GROUPS["session"],
                      [_session_line(e) for e in log if entity.id in e.created or entity.id in e.updated])
    return Page(_name(entity), tuple(lines))


def _hook_page(store, log, hook):
    lines = [Line(_say("encyclopedia_status", status=HOOK_STATUS_NAMES[hook.status]))]
    lines += _text_line("encyclopedia_trigger", "trigger", hook.trigger)
    lines += _text_line("encyclopedia_first_noted", "session", hook.session, _session_target(hook.session, log))
    lines += _text_line("encyclopedia_last_changed", "session", hook.updated,
                        _session_target(hook.updated, log))
    about = [_entity_line(store.entities[i]) for i in hook.about if i in store.entities]
    lines += section(MESSAGES["encyclopedia_about"], about)
    lines += section(ENCYCLOPEDIA_GROUPS["session"], [_session_line(e) for e in log if hook.id in e.hooks])
    return Page(_seed(hook), tuple(lines))


def _session_fact_lines(store, session):
    lines = []
    for entity in _sorted_entities(store):
        for fact in entity.facts:
            text = _fold(fact.text)
            if fact.session == session and text:
                lines.append(Line(_say("encyclopedia_session_fact", name=_name(entity), text=text,
                                       parts=", ".join(fact_parts(store, fact))), PageRef("entity", entity.id)))
    return lines


def _entity_section(store, heading, ids):
    return section(heading, [_entity_line(store.entities[i]) for i in ids if i in store.entities])


def _hook_section(store, ids):
    hooks = {h.id: h for h in store.hooks}
    return section(ENCYCLOPEDIA_GROUPS["hook"], [_hook_line(hooks[i]) for i in ids if i in hooks])


def _session_page(store, entry):
    lines = _text_line("encyclopedia_in_world_date", "date", entry.in_world_date)
    lines += _text_line("encyclopedia_summary", "summary", entry.summary)
    lines += _entity_section(store, MESSAGES["encyclopedia_created"], entry.created)
    lines += _entity_section(store, MESSAGES["encyclopedia_updated"], entry.updated)
    lines += section(MESSAGES["encyclopedia_facts"], _session_fact_lines(store, entry.session))
    lines += _hook_section(store, entry.hooks)
    return Page(entry.session, tuple(lines))


def _new_page(store, log):
    last = max(log, key=lambda e: e.session)
    date = _fold(last.in_world_date)
    session = _say("encyclopedia_briefing_dated_session", session=last.session, date=date) if date \
        else last.session
    lines = [Line(_say("encyclopedia_new_last", session=session), PageRef("session", last.session))]
    changes = _entity_section(store, MESSAGES["encyclopedia_created"], last.created)
    changes += _entity_section(store, MESSAGES["encyclopedia_updated"], last.updated)
    changes += _hook_section(store, last.hooks)
    lines += changes or [Line(MESSAGES["encyclopedia_new_nothing"])]
    return Page(MESSAGES["encyclopedia_new_title"], tuple(lines))


def _briefing_sessions(sessions):
    lines = []
    for entry in sessions:
        date = _fold(entry.in_world_date)
        text = _say("encyclopedia_briefing_dated_session", session=entry.session, date=date) if date \
            else entry.session
        lines.append(Line(text, PageRef("session", entry.session)))
        summary = _fold(entry.summary)
        if summary:
            lines.append(Line(summary))
    return lines


def _briefing_cast(store, sessions, hooks):
    ids = {i for e in sessions for i in (*e.created, *e.updated)} | {i for h in hooks for i in h.about}
    return [_entity_line(e) for e in _sorted_entities(store)
            if e.id in ids and e.kind in ALIGNED_KINDS and e.role != "pc"]


def briefing_lines(store, log, triggers=True):
    """The briefing's lines, or none without a log; `triggers=False` leaves out the hook trigger lines."""
    if not log:
        return ()
    sessions = sorted(log, key=lambda e: e.session)[-BRIEFING_SESSIONS:]
    hooks = open_hooks(store)
    hook_lines = []
    for hook in hooks:
        hook_lines.append(Line(_seed(hook), PageRef("hook", hook.id)))
        if triggers:
            hook_lines += _text_line("encyclopedia_trigger", "trigger", hook.trigger)
    lines = section(MESSAGES["encyclopedia_briefing_sessions"], _briefing_sessions(sessions))
    lines += section(MESSAGES["encyclopedia_briefing_cast"], _briefing_cast(store, sessions, hooks))
    lines += section(MESSAGES["encyclopedia_briefing_hooks"], hook_lines)
    return tuple(lines)


def _briefing_page(store, log):
    return Page(MESSAGES["encyclopedia_briefing_title"], briefing_lines(store, log))


def page_for(store, log, ref):
    """The page `ref` names in this snapshot, or None when it doesn't resolve."""
    if ref.kind == "entity" and ref.key in store.entities:
        return _entity_page(store, log, store.entities[ref.key])
    if ref.kind == "hook":
        hook = next((h for h in store.hooks if h.id == ref.key), None)
        return _hook_page(store, log, hook) if hook is not None else None
    if ref.kind == "session":
        entry = next((e for e in log if e.session == ref.key), None)
        return _session_page(store, entry) if entry is not None else None
    if ref.kind == "briefing" and ref.key == "" and log:
        return _briefing_page(store, log)
    if ref.kind == "new" and ref.key == "" and log:
        return _new_page(store, log)
    return None


def result_lines(store, hits):
    """One line per search hit, linking to the entity or hook it belongs to."""
    lines = []
    for hit in hits:
        if hit.kind == "hook":
            hook = next(h for h in store.hooks if h.id == hit.id)
            lines.append(Line(_say("encyclopedia_result_hook", seed=_seed(hook)), PageRef("hook", hit.id)))
            continue
        entity = store.entities[hit.id]
        if hit.kind == "entity":
            text = _say("encyclopedia_result_entity", name=_name(entity), descriptor=descriptor(entity))
            lines.append(_entity_line(entity, text))
        else:
            text = _say("encyclopedia_result_fact", name=_name(entity), text=_fold(hit.fact.text))
            lines.append(Line(text, PageRef("entity", hit.id)))
    return lines
