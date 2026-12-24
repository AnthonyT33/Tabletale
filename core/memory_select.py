"""Which part of a campaign's memory the AI hand-off carries: the entries a session mentions and the open hooks."""
import unicodedata

from core.fair_share import share_in_turns, share_limit
from core.memory_store import CampaignMemoryError, current_alignment, load_store

MEMORY_UNREADABLE = "(The campaign memory files couldn't be read, so they are left out this time.)"
ENTITY_HEADING = "### Mentioned in this session"
HOOK_HEADING = "### Quests afoot"
BACKGROUND_HEADING = "### Player character backgrounds"
BACKGROUND_INTRO = ("(Written by the group about the time before or outside the recordings. Use it to understand "
                    "the session. It is already known: don't report it as new, and keep it out of anything meant "
                    "for the players unless this session revealed it.)")
VALUE_LIMIT = 300
HAND_FACT_LIMIT = 5


def tokens(text):
    """Case-, accent- and spacing-insensitive word list: runs of letters and digits."""
    decomposed = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    words, current = [], []
    for c in folded:
        if c.isalnum():
            current.append(c)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def find_mentions(store, *texts):
    """`{entity id: count}` for entities whose name or alias occurs in the texts; each text is searched alone."""
    by_first = {}
    for entity in store.entities.values():
        for name in (entity.name, *entity.aliases):
            words = tuple(tokens(name))
            if words:
                by_first.setdefault(words[0], []).append((words, entity.id))
    counts = {}
    for text in texts:
        if not text:
            continue
        words = tokens(text)
        for i, word in enumerate(words):
            hit = {eid for name, eid in by_first.get(word, ())
                   if tuple(words[i:i + len(name)]) == name}
            for eid in hit:
                counts[eid] = counts.get(eid, 0) + 1
    return counts


def _value(text):
    folded = " ".join(text.split())
    return folded[:VALUE_LIMIT - 1] + "…" if len(folded) > VALUE_LIMIT else folded


def _names(store, ids):
    return [_value(store.entities[i].name) for i in ids if i in store.entities]


def descriptor(entity):
    if entity.kind != "person":
        return entity.kind
    if entity.role != "pc":
        return "person, NPC"
    player = _value(entity.player)
    return f"person, PC played by {player}" if player else "person, PC"


def fact_parts(store, fact):
    """The label parts after a fact's text: its session, who knows it, and whether it happened out of game."""
    if fact.known_by == "party":
        known = "party knows"
    elif fact.known_by == "characters":
        names = _names(store, fact.characters)
        known = f"known to {', '.join(names)}" if names else "known to some characters"
    else:
        known = "DM only"
    return [p for p in (_value(fact.session), known, "" if fact.in_game else "out of game",
                        "written by hand" if fact.by_hand else "") if p]


def _fact_line(store, fact):
    text = _value(fact.text)
    if not text:
        return None
    parts = fact_parts(store, fact)
    return f"  - Fact ({', '.join(parts)}): {text}"


def _noted_facts(entity, fact_limit):
    if fact_limit <= 0:
        return []
    return sorted((f for f in entity.facts if not f.by_hand), key=lambda f: f.session)[-fact_limit:]


def _hand_lines(store, entity, fact_limit):
    """The lines of the latest hand-written facts, newest first; they have no session to sort by."""
    if fact_limit <= 0:
        return []
    latest = [f for f in entity.facts if f.by_hand][-HAND_FACT_LIMIT:]
    return [line for line in (_fact_line(store, f) for f in reversed(latest)) if line]


def _background_part(store, budget):
    """Every person's background, mentioned or not; over `budget` characters only the longest are cut."""
    people = [(e, " ".join(e.background.split())) for _, e in sorted(store.entities.items())]
    people = [(e, text) for e, text in people if e.kind == "person" and text]
    if not people:
        return None
    limit = share_limit([len(text) for _, text in people], budget)
    lines = [BACKGROUND_HEADING, "", BACKGROUND_INTRO]
    for entity, text in people:
        if limit is not None and len(text) > limit:
            text = text[:max(limit - 1, 0)] + "…"
        lines.append(f"- **{_value(entity.name)}** ({descriptor(entity)}): {text}")
    return "\n".join(lines)


def _entity_block(store, entity, fact_limit, hand_lines=()):
    lines = [f"- **{_value(entity.name)}** ({descriptor(entity)})"]
    aliases = _value(", ".join(a for a in (" ".join(a.split()) for a in entity.aliases) if a))
    if aliases:
        lines.append(f"  - Also called: {aliases}")
    status = _value(entity.status)
    if status:
        lines.append(f"  - Status: {status}")
    alignment = current_alignment(entity)
    if alignment is not None:
        lines.append(f"  - Toward the party: {_value(alignment)}")
    summary = _value(entity.summary)
    if summary:
        lines.append(f"  - Summary: {summary}")
    noted = (_fact_line(store, f) for f in _noted_facts(entity, fact_limit))
    return "\n".join([*lines, *hand_lines, *(line for line in noted if line)])


def _hook_block(store, hook):
    lines = [f"- {_value(hook.seed)}"]
    trigger = _value(hook.trigger)
    if trigger:
        lines.append(f"  - Brings it back: {trigger}")
    names = _names(store, hook.about)
    if names:
        lines.append(f"  - About: {', '.join(names)}")
    return "\n".join(lines)


def _fitting(blocks, budget):
    """The blocks up to the first that goes over `budget`; it and every later one are left out."""
    spent = 0
    for position, block in enumerate(blocks):
        spent += len(block) + 1
        if spent > budget:
            return blocks[:position]
    return blocks


def _part(heading, kept, total):
    if not total:
        return None
    lines = [heading, "", *kept]
    if len(kept) < total:
        lines.append(f"- (Left out to keep this short: {total - len(kept)} more.)")
    return "\n".join(lines)


def _entity_part(store, entities, fact_limit, budget, hand_fact_budget):
    """Which entries are shown is settled before any hand-written fact is added, so those never push one out."""
    shown = entities[:len(_fitting([_entity_block(store, e, fact_limit) for e in entities], budget))]
    hand = [_hand_lines(store, e, fact_limit) for e in shown]
    taken = share_in_turns([[len(line) + 1 for line in lines] for lines in hand], hand_fact_budget)
    blocks = [_entity_block(store, e, fact_limit, lines[:n][::-1]) for e, lines, n in zip(shown, hand, taken)]
    return _part(ENTITY_HEADING, blocks, len(entities))


def open_hooks(store):
    """The open plot hooks, most recently changed first (`updated`, else `session`), ties by id."""
    ordered = sorted((h for h in store.hooks if h.status == "open"), key=lambda h: h.id)
    ordered.sort(key=lambda h: h.updated or h.session, reverse=True)
    return ordered


def select_memory(store, transcript_text, session_notes_text, *, fact_limit=5, entity_budget=12000,
                  hook_budget=4000, background_budget=12000, hand_fact_budget=12000):
    """The memory part of the hand-off: backgrounds, mentioned entities, then open hooks; `""` if none."""
    mentions = find_mentions(store, transcript_text, session_notes_text)
    ranked = sorted(mentions, key=lambda eid: (-mentions[eid], eid))
    by_recency = open_hooks(store)
    by_recency.sort(key=lambda h: 0 if mentions.keys() & set(h.about) else 1)
    hook_blocks = [_hook_block(store, h) for h in by_recency]
    parts = [_background_part(store, background_budget),
             _entity_part(store, [store.entities[eid] for eid in ranked], fact_limit, entity_budget,
                          hand_fact_budget),
             _part(HOOK_HEADING, _fitting(hook_blocks, hook_budget), len(hook_blocks))]
    return "\n\n".join(p for p in parts if p)


def memory_for_handoff(campaign_dir, transcript_text, session_notes_text):
    """`select_memory` over the campaign's store; an unusable store gives `MEMORY_UNREADABLE`."""
    try:
        store = load_store(campaign_dir)
    except CampaignMemoryError:
        return MEMORY_UNREADABLE
    return select_memory(store, transcript_text, session_notes_text)
