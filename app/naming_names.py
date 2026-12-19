"""Pure rules for player names typed on the naming screen: folding, finding a listed name, reading typed text."""


def fold_name(text):
    """The text with every run of whitespace folded to one space and the ends trimmed."""
    return " ".join(text.split())


def use_name(names, name):
    """The first listed name equal to `name` ignoring case; otherwise `name` is appended to `names` and returned."""
    for listed in names:
        if listed.casefold() == name.casefold():
            return listed
    names.append(name)
    return name


def typed_entry(text, options, new_index):
    """Read typed text against a card's option list: `(action, value)`.

    "ignore" changes nothing, "bad" is a refused dash, "pick" carries the index of the first option whose
    text matches ignoring case, and "name" carries the folded text as a player name. The option at
    `new_index` (the prompt entry) is ignored: the user is already typing."""
    name = fold_name(text)
    if name == "":
        return "ignore", None
    if name == "-":
        return "bad", None
    for k, option in enumerate(options):
        if option.casefold() == name.casefold():
            return ("ignore", None) if k == new_index else ("pick", k)
    return "name", name
