"""Rule-based review list over a campaign's memory store: proposals only, nothing is changed."""
import hashlib
import json
from dataclasses import dataclass

from core.memory_graph import LinkGraph
from core.memory_select import tokens

CONFIDENCES = ("high", "medium", "low")
AUDIT_KINDS = ("duplicate_entity", "party_mismatch", "pc_is_gm", "pc_not_in_party", "player_as_character",
               "table_talk", "duplicate_fact", "status_conflict", "unmatched_contradiction", "dangling_link",
               "dangling_hook", "singleton")
GM_KEYS = ("dungeonmaster", "gamemaster", "dm", "gm")
DEATH_WORDS = ("dead", "deceased", "killed", "slain", "destroyed")
TABLE_TALK_WORDS = ("real life", "irl", "dice", "d20", "nat 20", "natural 20", "rulebook", "house rule",
                    "house rules", "roll20", "snack", "snacks", "pizza", "joke", "joking", "lol", "bathroom",
                    "brb", "school shooting")
VALUE_LIMIT = 120


@dataclass(frozen=True)
class Proposal:
    """One suggestion. `entities` of a merge is `(source, target)`; `facts` are `(entity id, fact id)` pairs."""
    id: str
    kind: str
    confidence: str
    entities: tuple
    facts: tuple
    hooks: tuple
    missing: tuple
    session: str
    reason: str


@dataclass(frozen=True)
class Audit:
    proposals: tuple
    hidden: int


def fold(text):
    """The text on one line, cut to 120 characters."""
    folded = " ".join(text.split())
    return folded[:VALUE_LIMIT - 1] + "…" if len(folded) > VALUE_LIMIT else folded


def _words(text):
    return tuple(w for w in tokens(text) if w != "the")


def _key(text):
    return "".join(_words(text))


def is_gm_title(character):
    """True when a party "character" is really a game-master title, however it is spelled or punctuated."""
    return _key(str(character)) in GM_KEYS


def _shown(entity):
    return fold(entity.name) or fold(entity.id)


def _pid(kind, *key):
    payload = json.dumps([kind, *key], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"{kind}-{hashlib.sha256(payload).hexdigest()[:12]}"


def _blank(text):
    return not text.strip()


def _within(a, b, limit):
    """Whether the Levenshtein distance of two sequences is at most `limit`; stops early once it is not."""
    if abs(len(a) - len(b)) > limit:
        return False
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        if min(current) > limit:
            return False
        previous = current
    return previous[-1] <= limit


def _run(small, big):
    """Whether `small` is a shorter contiguous run of `big`."""
    return len(small) < len(big) and any(big[i:i + len(small)] == small for i in range(len(big) - len(small) + 1))


class _Found:
    def __init__(self, rejected):
        self.rejected, self.items, self.hit = rejected, [], set()

    def allowed(self, pid):
        if pid in self.rejected:
            self.hit.add(pid)
            return False
        return True

    def add(self, kind, key, confidence, reason, *, entities=(), facts=(), hooks=(), missing=(), session=""):
        pid = _pid(kind, *key)
        if self.allowed(pid):
            self.items.append(Proposal(pid, kind, confidence, tuple(entities), tuple(facts), tuple(hooks),
                                       tuple(missing), session, reason))


def _names(entity):
    """`(text, words, joined key)` for the name, then the aliases in sorted order; unnameable ones dropped."""
    names = []
    for text in (entity.name, *sorted(set(entity.aliases))):
        words = _words(text)
        if words:
            names.append((text, words, "".join(words)))
    return names


def _rank(entity):
    first = (1, "") if _blank(entity.first_seen) else (0, entity.first_seen)
    return (0 if entity.role == "pc" else 1, -len(entity.facts), first, entity.id)


def merge_direction(a, b):
    """`(source, target)` for merging two entries: the target is the one to keep."""
    return (a, b) if _rank(a) > _rank(b) else (b, a)


def _compare(a, b):
    """`(confidence, verb, x, y)` for one pair of names, or None."""
    (text_a, words_a, key_a), (text_b, words_b, key_b) = a, b
    if key_a == key_b:
        return "high", "matches", text_a, text_b
    shorter = min(len(key_a), len(key_b))
    if shorter >= 5 and _within(key_a, key_b, 1 if shorter <= 9 else 2):
        return "medium", "is spelled like", text_a, text_b
    for small, big, key, x, y in ((words_a, words_b, key_a, text_a, text_b), (words_b, words_a, key_b, text_b, text_a)):
        if len(key) >= 3 and _run(small, big):
            return "low", "is part of", x, y
    return None


def _evidence(source_names, target_names):
    best = None
    for a in source_names:
        for b in target_names:
            found = _compare(a, b)
            if found and (best is None or CONFIDENCES.index(found[0]) < CONFIDENCES.index(best[0])):
                best = found
    return best


def _merges(entities, found):
    """Merge proposals, one per source entity into its best target. Returns the ids of the sources."""
    names = {e.id: _names(e) for e in entities}
    options = {}
    for i, a in enumerate(entities):
        for b in entities[i + 1:]:
            if a.kind != b.kind:
                continue
            key_a, key_b = _key(a.player), _key(b.player)
            if a.role == b.role == "pc" and key_a and key_b and key_a != key_b:
                continue
            source, target = merge_direction(a, b)
            evidence = _evidence(names[source.id], names[target.id])
            if evidence is None or not found.allowed(_pid("duplicate_entity", *sorted([a.id, b.id]))):
                continue
            options.setdefault(source.id, []).append(
                ((CONFIDENCES.index(evidence[0]), _rank(target)), source, target, evidence))
    for source_id, choices in options.items():
        _, source, target, (confidence, verb, x, y) = min(choices, key=lambda c: c[0])
        reason = (f'"{_shown(source)}" may be the same {source.kind} as "{_shown(target)}": '
                  f'"{fold(x)}" {verb} "{fold(y)}".')
        found.add("duplicate_entity", sorted([source.id, target.id]), confidence, reason,
                  entities=(source.id, target.id), session=source.first_seen)
    return set(options)


def _party_index(party):
    gm_players, characters, players = set(), {}, set()
    for player, character in party.items():
        player_key, character_key = _key(str(player)), _key(str(character))
        if player_key:
            players.add(player_key)
        if character_key in GM_KEYS:
            if player_key:
                gm_players.add(player_key)
        elif character_key and character_key not in characters:
            characters[character_key] = (str(player), player_key)
    return gm_players, characters, players


def _mapping(entities, index, found):
    gm_players, characters, players = index
    if not characters:
        return
    for e in (e for e in entities if e.kind == "person"):
        names = _names(e)
        player_key = _key(e.player)
        shown = _shown(e)
        match = next((characters[k] for _, _, k in names if k in characters), None)
        if match is not None:
            if e.role != "pc" or player_key != match[1]:
                says = f"says {fold(e.player)} does" if fold(e.player) else "has no player for them"
                found.add("party_mismatch", [e.id], "high",
                          f"The campaign settings say {fold(match[0])} plays {shown}, but the campaign memory {says}.",
                          entities=(e.id,))
        elif e.role == "pc" and player_key in gm_players:
            found.add("pc_is_gm", [e.id], "high",
                      f"{shown} is marked as played by {fold(e.player)}, who runs the game in the campaign settings.",
                      entities=(e.id,))
        elif e.role == "pc":
            found.add("pc_not_in_party", [e.id], "medium",
                      f"{shown} is marked as a player's character, but the campaign settings don't list them.",
                      entities=(e.id,))
        if any(k in players and k not in characters for _, _, k in names):
            found.add("player_as_character", [e.id], "medium",
                      f'"{shown}" is a player\'s name in the campaign settings, so this entry may be about '
                      "the player rather than a character.", entities=(e.id,))


def _table_talk(entities, words, found):
    phrases = [(w, tuple(tokens(w))) for w in words]
    for e in entities:
        for fact in e.facts:
            if not fact.in_game:
                continue
            text = tuple(tokens(fact.text))
            hits = [w for w, p in phrases if p and any(text[i:i + len(p)] == p for i in range(len(text) - len(p) + 1))]
            if hits:
                listed = ", ".join(f'"{fold(w)}"' for w in hits)
                found.add("table_talk", [e.id, fact.id], "medium" if len(hits) > 1 else "low",
                          f"This note about {_shown(e)} mentions {listed}, so it may be table talk rather than "
                          "something that happened in the game.", facts=((e.id, fact.id),), session=fact.session)


def _keep_rank(fact):
    return (1 if _blank(fact.session) else 0, "" if _blank(fact.session) else fact.session, fact.id)


def _repeated_facts(entities, found):
    for e in entities:
        ranked = sorted(((f, tuple(tokens(f.text))) for f in e.facts), key=lambda item: _keep_rank(item[0]))
        options = {}
        for i, (keep, keep_words) in enumerate(ranked):
            for j in range(i + 1, len(ranked)):
                source, words = ranked[j]
                if words and words == keep_words:
                    confidence = "high"
                elif len(words) >= 5 and len(keep_words) >= 5 and _within(words, keep_words, 1):
                    confidence = "low"
                else:
                    continue
                if found.allowed(_pid("duplicate_fact", e.id, *sorted([keep.id, source.id]))):
                    options.setdefault(j, []).append(((CONFIDENCES.index(confidence), i), confidence, keep))
        for j, choices in options.items():
            _, confidence, keep = min(choices, key=lambda c: c[0])
            source = ranked[j][0]
            same = "the same" if confidence == "high" else "almost the same"
            found.add("duplicate_fact", [e.id, *sorted([keep.id, source.id])], confidence,
                      f"Two notes about {_shown(e)} say {same} thing.",
                      facts=((e.id, source.id), (e.id, keep.id)), session=source.session)


def _status_conflicts(entities, found):
    dead = set(DEATH_WORDS)
    for e in entities:
        if not dead & set(tokens(e.status)):
            continue
        dated = [f for f in e.facts if not _blank(f.session)]
        mentions = sorted(f.session for f in dated if dead & set(tokens(f.text)))
        if not mentions:
            continue
        later = sorted((f.session, f.id) for f in dated
                       if f.session > mentions[0] and not dead & set(tokens(f.text)))
        if later:
            found.add("status_conflict", [e.id], "low",
                      f'{_shown(e)} is marked "{fold(e.status)}", but notes from later sessions still describe them.',
                      facts=tuple((e.id, fact_id) for _, fact_id in later), session=mentions[0])


def _says(claim, other):
    """Whether two token lists are equal, or the shorter (at least 3 words) is a run of the longer."""
    if claim == other:
        return True
    small, big = sorted((claim, other), key=len)
    return len(small) >= 3 and _run(tuple(small), tuple(big))


def _unmatched_contradictions(entities, found):
    everything = [(e.id, n, f, tokens(f.text)) for e in entities for n, f in enumerate(e.facts)]
    for e in entities:
        for n, fact in enumerate(e.facts):
            if _blank(fact.contradicts):
                continue
            claim = tokens(fact.contradicts)
            earlier = (g for owner, m, g, words in everything
                       if (owner, m) != (e.id, n) and (_blank(g.session) or _blank(fact.session)
                                                       or g.session < fact.session)
                       and claim and words and _says(claim, words))
            if next(earlier, None) is None:
                found.add("unmatched_contradiction", [e.id, fact.id], "low",
                          f'A note about {_shown(e)} says it contradicts "{fold(fact.contradicts)}", '
                          "but no earlier note says that.", facts=((e.id, fact.id),), session=fact.session)


def _dangling(store, graph, found):
    hooks = {}
    for hook in store.hooks:
        hooks.setdefault(hook.id, hook)
    for d in graph.dangling():
        if d.kind == "link":
            found.add("dangling_link", [d.source, d.target, d.relation, d.session], "high",
                      f"{_shown(store.entities[d.source])} links to {fold(d.target)}, "
                      "which is not in the campaign memory.",
                      entities=(d.source,), missing=(d.target,), session=d.session)
        else:
            hook = hooks[d.source]
            found.add("dangling_hook", [d.source, d.target], "high",
                      f'The quest "{fold(hook.seed)}" is about {fold(d.target)}, which is not in the campaign memory.',
                      hooks=(d.source,), missing=(d.target,), session=hook.session)


def _singletons(entities, graph, character_keys, merge_sources, found):
    linked_to = {link.to for e in entities for link in e.links if link.to != e.id}
    in_notes = {c for e in entities for f in e.facts for c in f.characters}
    for e in entities:
        if (len(e.facts) != 1 or e.links or e.role == "pc" or e.id in linked_to or e.id in in_notes
                or e.id in merge_sources or graph.hooks_about(e.id)
                or any(k in character_keys for _, _, k in _names(e))):
            continue
        sessions = graph.sessions_of(e.id)
        if len(sessions) == 1:
            found.add("singleton", [e.id], "low",
                      f"{_shown(e)} appears in one note from one session and nothing links to it, "
                      "so it may be a misheard name.", entities=(e.id,), session=sessions[0])


def audit_memory(store, log=(), party=None, *, rejected=frozenset(), table_talk_words=TABLE_TALK_WORDS):
    """The deterministic review list for a store; ids in `rejected` are left out and counted in `hidden`."""
    found = _Found(frozenset(rejected))
    entities = sorted(store.entities.values(), key=lambda e: e.id)
    graph = LinkGraph(store, log)
    index = _party_index(party or {})
    merge_sources = _merges(entities, found)
    _mapping(entities, index, found)
    _table_talk(entities, table_talk_words, found)
    _repeated_facts(entities, found)
    _status_conflicts(entities, found)
    _unmatched_contradictions(entities, found)
    _dangling(store, graph, found)
    _singletons(entities, graph, set(index[1]), merge_sources, found)
    items = sorted(found.items, key=lambda p: (CONFIDENCES.index(p.confidence), AUDIT_KINDS.index(p.kind), p.id))
    return Audit(tuple(items), len(found.hit))
