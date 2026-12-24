"""The rules for names: when two are the same, and undoing a name the local model copied back with its brackets."""
import re
import unicodedata
from dataclasses import replace

_ALSO_CALLED = re.compile(r"\(\s*also\s+called\b\s*:?", re.IGNORECASE)
_BRACKET = re.compile(r"(.*)\(([^()]*)\)\s*", re.DOTALL)


def name_key(text):
    """The text under which two names are the same: spacing, case and Unicode form ignored."""
    return unicodedata.normalize("NFC", " ".join(text.split())).casefold()


def plays_pairs(entities, party=None):
    """Who plays whom, as `(character key, player key)`, from stored entries and the party settings."""
    pairs = [(e.name, e.player) for e in entities] + [(c, p) for p, c in (party or {}).items()]
    return frozenset((name_key(c), name_key(p)) for c, p in pairs if name_key(c) and name_key(p))


def bare_name(text, plays):
    """`X` for a copied `X (also called: ...)` or `X (its player)`; any other text comes back unchanged."""
    while True:
        mark = _ALSO_CALLED.search(text)
        if mark:
            head = text[:mark.start()]
        else:
            bracket = _BRACKET.fullmatch(text)
            if not bracket or (name_key(bracket[1]), name_key(bracket[2])) not in plays:
                return text
            head = bracket[1]
        if not head.strip():
            return text
        text = head.strip()


def _is_copy(text, plays):
    return bare_name(text, plays) != text


def _names_in_brackets(text):
    mark = _ALSO_CALLED.search(text)
    if not mark:
        return
    for piece in _ALSO_CALLED.sub(",", text[mark.end():]).split(","):
        piece = piece.strip()
        while piece.endswith(")") and piece.count(")") > piece.count("("):
            piece = piece[:-1].strip()
        yield piece


def borrowed_keys(own_key, aliases, plays):
    """Keys of the names one record took from another entry's copied text."""
    keys = set()
    for alias in aliases:
        bare = bare_name(alias, plays)
        if bare != alias and name_key(bare) != own_key:
            keys.add(name_key(bare))
            keys.update(name_key(bare_name(n, plays)) for n in _names_in_brackets(alias))
    return keys - {"", own_key}


def real_aliases(aliases, borrowed, plays):
    """One record's aliases that are neither copied text nor borrowed from it."""
    return [a for a in aliases if not _is_copy(a, plays) and name_key(a) not in borrowed]


def clean_aliases(entities):
    """The stored entries without their copied aliases; plain aliases are left alone."""
    plays = plays_pairs(entities.values())
    return {entity_id: replace(e, aliases=tuple(a for a in e.aliases if not _is_copy(a, plays)))
            for entity_id, e in entities.items()}


def as_player_character(entity, party):
    """A person who answers to a character in the settings, as that player's pc; any other entry unchanged."""
    players = {}
    for player, character in party.items():
        if name_key(character):
            players.setdefault(name_key(character), player)
    if entity.kind == "person":
        for ref in (entity.name, *entity.aliases):
            if name_key(ref) in players:
                return replace(entity, role="pc", player=players[name_key(ref)])
    return entity


def resolve(entities, ref, plays):
    """The ids of the entries `ref` means: the one with that id, then any with it as a name or alias."""
    found = [ref] if ref in entities else []
    key = name_key(bare_name(ref, plays))
    if key:
        found += [i for i, e in entities.items()
                  if i not in found and key in {name_key(n) for n in (e.name, *e.aliases)}]
    return found


def record_targets(entities, raw_name, aliases, plays):
    """The ids of every entry meant by a memory record that gives no id."""
    name = bare_name(raw_name, plays)
    real = real_aliases(aliases, borrowed_keys(name_key(name), aliases, plays), plays)
    return {i for ref in (name, *real) for i in resolve(entities, ref, plays)}


def name_list(proposals, plays):
    """`(name, aliases)` per name from the model's `(name, aliases)` records, first seen first, all bare."""
    seen = {}
    for name, aliases in proposals:
        name = bare_name(name, plays)
        key = name_key(name)
        known = seen.setdefault(key, (name, {}))[1]
        for alias in real_aliases(aliases, borrowed_keys(key, aliases, plays), plays):
            if name_key(alias) not in ("", key):
                known.setdefault(name_key(alias), alias)
    return [(name, tuple(known.values())) for name, known in seen.values()]
