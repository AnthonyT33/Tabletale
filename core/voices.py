"""Character-voice identity: who a row or voiceprint entry is, and its display text. Stdlib only."""


def fold(text):
    return " ".join(text.split())


def voice_key(player, character):
    return f"{player} as {character}"


def row_identity(row):
    """`(player, character)` when a speakers row is a character voice, else None."""
    if not isinstance(row, dict):
        return None
    name, character = row.get("name"), row.get("character")
    if not isinstance(name, str) or not isinstance(character, str):
        return None
    player, character = name.strip(), fold(character)
    if player in ("", "-") or not character:
        return None
    return player, character


def voice_identity(entry):
    """`(player, character)` recorded on a voiceprint entry, or None for a plain entry."""
    if not isinstance(entry, dict):
        return None
    player, character = entry.get("player"), entry.get("character")
    if not isinstance(player, str) or not isinstance(character, str):
        return None
    player, character = player.strip(), fold(character)
    return (player, character) if player and character else None


def speaker_display(row):
    ident = row_identity(row)
    if ident:
        return f"{ident[1]} ({ident[0]})"
    return row["name"].strip() or row["placeholder"]


def _overlap(a_turns, b_turns):
    return any(max(a[0], b[0]) < min(a[1], b[1]) for a in a_turns for b in b_turns)


def suggest_same_player(turns, labels, tracks):
    """Pairs of labels on one per-person track whose talk never overlaps, in `labels` order."""
    talk = {label: [] for label in labels}
    for start, end, label in turns:
        if label in talk:
            talk[label].append((start, end))
    pairs = []
    for i, a in enumerate(labels):
        track = tracks.get(a)
        if not isinstance(track, str) or not track or not talk[a]:
            continue
        for b in labels[i + 1:]:
            if tracks.get(b) == track and talk[b] and not _overlap(talk[a], talk[b]):
                pairs.append((a, b))
    return pairs
