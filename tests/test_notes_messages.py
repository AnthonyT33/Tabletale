import pytest

TEXTS = {
    "notes_saving": "Saving…",
    "notes_saved_at": "Saved at {time}",
    "notes_saved": "Saved",
    "notes_failed": ("Still trying to save your notes for {session}. Check the drive is connected and has "
                     "free space."),
    "check_fail_table": ("No game audio yet. Check Roll20 plays through your headphones. Fine if nobody has "
                         "spoken."),
}


@pytest.mark.parametrize("key", TEXTS)
def test_the_notes_wording(key):
    from app.messages import MESSAGES
    assert MESSAGES[key] == TEXTS[key]


def test_the_failed_status_says_not_saved():
    from app.messages import MESSAGES
    assert MESSAGES["notes_not_saved"].startswith("Not saved")


@pytest.mark.parametrize("key, buttons, words", [
    ("notes_purpose", ("handoff_button", "share_button"), ("Optional",)),
    ("handoff_notes_purpose", ("handoff_copy", "share_button"), ()),
])
def test_each_purpose_line_names_the_buttons_that_use_the_notes(key, buttons, words):
    from app.messages import MESSAGES
    text = MESSAGES[key]
    for label in [MESSAGES[button] for button in buttons] + list(words):
        assert label in text, label
    for absent in ("memory", "claude", "chatgpt", "gemini", "copilot"):
        assert absent not in text.casefold(), absent
