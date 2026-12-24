"""The wording of the Backgrounds, Edit facts, status and summary, Add an entry and Rename or delete dialogs."""
import string

PREFIX = "memory_edit_"
NAMED = {
    "backgrounds_button": "Backgrounds…",
    "facts_button": "Edit facts…",
    "backgrounds_title": "Character backgrounds: {campaign}",
    "facts_title": "Facts about {name}",
    "backgrounds_intro": ("Who are the player characters, and what happened before the recordings? The AI "
                          "reads this each time it writes notes. Put the most important things first."),
    "row": "{character} ({player})",
    "row_unsaved": "{row} — not saved yet",
    "unsaved": "Not saved yet",
    "length": "{count} of {limit} characters",
    "length_over": "{count} of {limit} characters: {over} too many",
    "no_characters": ('No player characters yet. Open Setup, choose "Add a campaign" with the same name, and '
                      "fill in who plays whom."),
    "players_unreadable": ("Couldn't read who plays whom, so only characters already in the notes are listed. "
                           'Open Setup and choose "Add a campaign" with the same name to save them again.'),
    "saved_version": "Saved in the campaign now",
    "page_background": "Background",
    "facts_hint": "Facts you write or change here stay as you wrote them. Later AI notes can't undo them.",
    "facts_empty": "No facts about {name} yet. Press Add a fact to write one.",
    "add": "Add a fact",
    "change": "Change",
    "delete": "Delete",
    "save": "Save",
    "cancel": "Cancel",
    "form_add": "New fact",
    "form_change": "Change this fact",
    "locked": "Save or cancel to pick another fact.",
    "who": "Who knows this?",
    "who_dm": "Only the Dungeon Master",
    "who_party": "The party",
    "who_names": "Only {names}",
    "who_some": "Only some characters",
    "delete_question": ('Delete this fact?\n\n"{text}"\n\nThe AI can\'t add the same sentence to this entry '
                        "again."),
    "delete_yes": "Delete the fact",
    "delete_no": "Keep it",
    "close_question": "You've typed something that isn't saved. Close without saving?",
    "saved": "Saved.",
    "busy": ("Tabletale is working on a session, so nothing can be saved here until it ends. What you typed "
             "stays."),
    "blank": "Type the fact first, or press Cancel.",
    "too_long_background": ("That is {count} characters and the limit is {limit}. Shorten it, then press Save "
                            "again."),
    "too_long_fact": "That is {count} characters and the limit is {limit}. Shorten it, or split a fact in two.",
    "duplicate": "This entry already has that fact.",
    "changed_background": ("This background changed since you opened it, so nothing was saved. Yours is above "
                           "and the saved one is below it. Press Save to keep yours."),
    "changed_fact": ("This fact changed since you opened it, so nothing was saved. The list shows the current "
                     "version; what you typed is still here."),
    "changed_delete": ("This fact changed since you opened it, so it wasn't deleted. The list shows the "
                       "current version."),
    "not_saved": ("Couldn't save. Check the drive has free space and that you can save files in {folder}, then "
                  "try again."),
    "unreadable": "Couldn't read the campaign memory file {path}. Fix or move that file, then open this again.",
    "details_button": "Edit summary…",
    "details_tip": "Edit the status and summary",
    "details_title": "Status and summary of {name}",
    "status": "Status",
    "summary": "Summary",
    "details_hint": ("What you write here stays: later AI notes won't change it. Clear a box to let the AI "
                     "write it again."),
    "by_hand": "{text} (written by hand)",
    "by_hand_mark": "Written by hand",
    "too_long_details": ("The {field} is {count} characters and the limit is {limit}. Shorten it, then press "
                         "Save again."),
    "changed_details": ("This changed since you opened it, so nothing was saved. The saved text is next to "
                        "yours. Press Save to keep yours."),
    "details_gone": ("This entry is no longer in the campaign memory, so nothing was saved. Copy your text if "
                     "you need it, then close this window."),
    "entry_button": "Add an entry…",
    "entry_title": "Add an entry: {campaign}",
    "entry_intro": ("Add someone or something from before the recordings. The AI reads it when a session "
                    "mentions one of its names."),
    "entry_kind": "Kind",
    "entry_person": "Person (not a player character)",
    "entry_place": "Place",
    "entry_faction": "Faction",
    "entry_name": "Name",
    "entry_names": "Other names (optional)",
    "entry_summary": "Summary (optional)",
    "entry_names_hint": "Names used at the table, separated by commas.",
    "entry_check": "Choose a kind and type a name. You can change both later, and add facts next.",
    "entry_add": "Add",
    "too_long_entry": ("{field}: {count} characters, and the limit is {limit}. Shorten it, then press Add "
                       "again."),
    "entry_names_field": "Other names",
    "exists": ('"{typed}" already belongs to {entry}. To write more about it, close this and open that entry. '
               "If you mean something else, use a name that tells them apart."),
    "player_character": ('"{typed}" is a player character. To write about them, close this and press '
                         "Backgrounds…. If you mean something else, use a name that tells them apart."),
    "players_needed": ("Couldn't read who plays whom, so nothing was added. Copy your text if you need it and "
                       'close this. Then open Setup and choose "Add a campaign" with the same name to save the '
                       "players again."),
    "rename_button": "Rename or delete…",
    "rename_tip": "Change the name or kind, or delete this entry",
    "rename_title": "Rename or delete: {name}",
    "rename_hint": "The entry keeps its facts, links and quests. Notes already written keep the old name.",
    "kind_person": "Person",
    "kind_item": "Item",
    "kind_thread": "Plot thread",
    "keep_old": "Keep the old name as another name",
    "keep_old_note": ('So notes that say "{old}" still find this entry. Untick it only if that name means '
                      "something else."),
    "old_always": '"{old}" stays as another name, because it is the character\'s name in Setup.',
    "old_never": '"{old}" won\'t stay as another name, because something else has that name.',
    "kind_loses": "A change to {kind} also removes: {lost}.",
    "loses_alignment": "ally or enemy history",
    "loses_voice": "link to a saved voice",
    "entry_delete": "Delete…",
    "entry_delete_question": ('Delete "{name}"?\n\nFacts that go with it: {count}. The AI can\'t add it again '
                              "under any of its names, and you can't undo this here.\n\nIf it is the same as "
                              "another entry, keep it and merge the two instead: Review suggestions…, Merge two "
                              "entries."),
    "entry_delete_yes": "Delete the entry",
    "rename_exists": ('"{typed}" already belongs to {entry}. If both are the same, give them the same kind, then '
                      "close this and merge them: Review suggestions…, Merge two entries. If not, use a name that "
                      "tells them apart."),
    "name_is_player": '"{typed}" is a player character, so only a person can have that name.',
    "player_kind": "This is a player character's entry, so it has to stay a person.",
    "player_delete": ("This is a player character's entry, so it can't be deleted. If they have left the "
                      "campaign, close this and change who plays whom in Setup first."),
    "has_background": ("This entry has a background, which only a person can have. Close this and clear it in "
                       "Backgrounds… first, then change the kind."),
    "changed_entry": ("This entry changed since you opened it, so nothing was saved. Close this window and open "
                      "it again."),
    "changed_entry_delete": ("This entry changed since you were asked, so it wasn't deleted. Close this window to "
                             "see what changed, or press Delete… again."),
    "rename_players_needed": ("Couldn't read who plays whom, so nothing was changed. Close this, then open Setup "
                              'and choose "Add a campaign" with the same name to save the players again.'),
}
FORBIDDEN = ("claude", "chatgpt", "gemini", "you, the dm", "as the dm", "you are the dungeon master",
             "you, the dungeon master")


def test_every_background_and_fact_string_reads_as_designed_and_never_calls_the_reader_the_dm():
    from app.messages import MESSAGES
    found = {key: text for key, text in MESSAGES.items() if key.startswith(PREFIX)}

    assert {name: found.get(PREFIX + name) for name in NAMED} == NAMED
    for key, text in found.items():
        names = [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]
        assert all(name.isidentifier() for name in names), key
        assert not any(word in text.casefold() for word in FORBIDDEN), key
        if key != PREFIX + "who_dm":
            assert "dungeon master" not in text.casefold(), key
