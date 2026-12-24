"""The review dialog's wording."""
import string

PREFIX = "memory_review_"
NAMED = {
    "title": "Review suggestions: {campaign}",
    "intro": ("Tabletale checked this campaign's notes for likely mistakes. Nothing changes until you choose. "
              "Dismissed suggestions stay hidden."),
    "tab": "Suggestions ({count})",
    "merge_tab": "Merge two entries",
    "row": "{confidence}: {text}",
    "details": "Details",
    "info_only": "Tabletale can't fix this kind for you. Dismiss it if the note is fine, or leave it here.",
    "rows_empty": ("No suggestions right now. If something is stored twice under different names, "
                   "open Merge two entries."),
    "hidden": "Dismissed suggestions: {count}.",
    "filter": "Type part of a name",
    "picked": "Picked: {entry}",
    "pick_first": "Pick the first entry. The ones it can be merged with then show here.",
    "no_second": "There is no other entry of this kind to merge with.",
    "copy_first": "A copy of the campaign memory is made first. There is no undo button.",
    "busy": ("Tabletale is working on a session. You can look around, but nothing can be changed here "
             "until it finishes."),
}
TEXTS = (
    "Review suggestions…", "Likely", "Possible", "Unsure", "Merge…", "Not the same", "Dismiss",
    '"{text}" ({session})', "and {count} more", "{name} ({descriptor}; facts: {count})",
    "Is one person, place or thing stored twice under different names? Pick both.",
    "First entry", "Second entry", "Which name should stay?", "Merge", "Cancel",
    '{drop} becomes part of {keep}. Its facts, connections and quests move over, and "{drop_name}" stays as '
    "another name, so later sessions find the right entry.",
    "One is marked as played by {first} and the other by {second}. The merged entry will say {player}.",
    'Merged: "{drop}" is now part of "{keep}". A copy from before is in {folder}.',
    "Couldn't make a safety copy of the campaign memory, so nothing was changed. Free some disk space, check "
    "that you can save files in {folder}, then try again.",
    "The merge stopped partway. Nothing was lost: merge the same two entries again to finish it. A copy from "
    "before is in {folder}.",
    "One of these entries isn't there any more. The list has been updated.",
    "Couldn't save your answer. Check that you can save files in {folder}, then try again.",
    "Couldn't read your earlier answers in {path}, so dismissed suggestions show again and new answers can't "
    "be saved. Fix or move that file, then open this again.",
    "Couldn't read the campaign memory file {path}. Fix or move that file, then open this again.",
    "Couldn't read who plays whom, so suggestions about players are missing. Open Setup and choose "
    '"Add a campaign" with the same name to save them again.',
)
FORBIDDEN = ("claude", "dungeon master", "you, the dm", "as the dm")


def test_every_review_string_reads_as_designed_names_no_assistant_and_never_calls_the_reader_the_dm():
    from app.messages import MESSAGES
    review = {key: text for key, text in MESSAGES.items() if key.startswith(PREFIX)}

    assert {name: review.get(PREFIX + name) for name in NAMED} == NAMED
    assert [text for text in TEXTS if text not in review.values()] == []
    for key, text in review.items():
        names = [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]
        assert all(name.isidentifier() for name in names), key
        assert not any(word in text.casefold() for word in FORBIDDEN), key
