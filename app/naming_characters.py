"""Pure rules for the naming screen's character box: who a card offers, ids, typed matches, hints."""
from app.messages import MESSAGES
from core.voices import fold, row_identity, voice_identity, voice_key

UNNAMED, NAME, MUSIC, SAME = "unnamed", "name", "music", "same"
OWN = ("", "")


def offered(people, player):
    """`(text, id)` of each person this player may play, sorted by name."""
    pairs = [(fold(e.name), e.id) for e in people if e.player in ("", player)]
    return sorted(pairs, key=lambda p: (p[0].casefold(), p[1]))


def card_pairs(people, choice, current):
    """For a card set to a name or to Not named yet: the own-voice pair, the people it may play, and the current
    character if unlisted. An unnamed card offers only people with no player. Empty for any other choice."""
    if choice[0] not in (NAME, UNNAMED):
        return []
    pairs = [OWN, *offered(people, choice[1] if choice[0] == NAME else "")]
    if current[0] and current not in pairs:
        pairs.append(current)
    return pairs


def character_box(pairs, current):
    """`(option texts, selected index)` for a card's character drop-down; empty and -1 when the box is off."""
    if not pairs:
        return [], -1
    return [MESSAGES["naming_own_voice"], *(p[0] for p in pairs[1:])], pairs.index(current)


def loaded_id(people, player, character):
    """The id of the one person whose voice this is, else empty."""
    matches = [e.id for e in people if e.voice == voice_key(player, character) and e.player in ("", player)]
    return matches[0] if len(matches) == 1 else ""


def loaded_character(people, row):
    """`(character, id)` a speakers row was saved with; a missing id is taken from the person's voice."""
    ident = row_identity(row)
    if not ident:
        return OWN
    return ident[1], row.get("character_id") or loaded_id(people, *ident)


def reset_character(old_choice, new_choice, loaded_name, loaded_pair, current, people, voiceprints):
    """A different choice drops the character, except going back to the loaded name restores the loaded one.

    A character set while the card was Not named yet survives the player being chosen, matched again for that player."""
    if new_choice == old_choice:
        return current
    if old_choice[0] == UNNAMED and new_choice[0] == NAME and current != OWN:
        if current[1]:
            return current
        return match_typed(current[0], card_pairs(people, new_choice, current), voiceprints, new_choice[1])
    return loaded_pair if new_choice == (NAME, loaded_name) else OWN


def unplayed_character(choices, characters):
    """Index of the first card that has a character but no player, else None."""
    for i, (choice, character) in enumerate(zip(choices, characters)):
        if choice[0] == UNNAMED and character[0]:
            return i
    return None


def match_typed(text, pairs, voiceprints, player):
    """A typed character name as a pair: an option, else the player's voiceprint character, else the text."""
    typed = fold(text).casefold()
    for pair in pairs:
        if pair[0].casefold() == typed:
            return pair
    known = sorted(c for p, c in filter(None, map(voice_identity, voiceprints.values()))
                   if p == player and c.casefold() == typed)
    return (known[0], "") if known else (fold(text), "")


def read_typed(text, choice, pairs, current, voiceprints):
    """The pair a character typed into a card means, or None when it changes nothing.

    Text equal to what the box already shows keeps the current pair, so a same-named person picked by id is not swapped."""
    typed = fold(text)
    if not pairs or not typed:
        return None
    own = MESSAGES["naming_own_voice"]
    if typed == (current[0] or own):
        return current
    if typed.casefold() == own.casefold():
        return OWN
    return match_typed(typed, pairs, voiceprints, choice[1] if choice[0] == NAME else "")


def confirm_text(players, characters):
    """The save question: the players and the player-and-character voices about to be written."""
    if characters:
        voices = [MESSAGES["naming_character_voice"].format(player=p, character=c) for p, c in characters]
        return MESSAGES["naming_save_confirm_voices"].format(
            names=", ".join(players) or MESSAGES["naming_none_listed"], characters=", ".join(voices))
    if players:
        return MESSAGES["naming_save_confirm"].format(names=", ".join(players))
    return MESSAGES["naming_save_confirm_none"]


def hint_texts(speakers, pairs):
    """For each card, the hint naming the other cards suggested as the same player, or empty."""
    keys, titles = list(speakers), [row["placeholder"] for row in speakers.values()]
    partners = {k: set() for k in keys}
    for a, b in pairs:
        if a in partners and b in partners and a != b:
            partners[a].add(b)
            partners[b].add(a)
    names = [[titles[j] for j, other in enumerate(keys) if other in partners[k]] for k in keys]
    return [MESSAGES["naming_same_player_hint"].format(titles=", ".join(n)) if n else "" for n in names]
