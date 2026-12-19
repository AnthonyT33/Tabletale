import string

import pytest

PLACEHOLDERS = {
    "update_window_title": set(), "update_offer_title": {"version"}, "update_offer_current": {"version", "current"},
    "update_notes_name": set(), "update_offer_explain": set(), "update_button": set(), "update_later": set(),
    "update_skip": set(), "update_downloading_title": {"version"}, "update_starting": set(),
    "update_progress": {"received", "total"}, "update_cancel": set(), "update_closing": set(),
    "update_failed_title": set(), "update_offline": set(), "update_server": set(), "update_mismatch": set(),
    "update_disk": set(), "update_launch_failed": set(), "update_busy": set(), "update_close": set(),
    "update_no_notes": set(), "changelog_title": {"version"}, "changelog_done": set(),
    "update_unfinished_title": set(), "update_unfinished": {"version", "current"}, "update_ok": set(),
}
FAILED_KEYS = ("update_offline", "update_server", "update_mismatch", "update_disk", "update_launch_failed",
               "update_busy")
EXACT = {
    "update_button": "Update", "update_later": "Remind me later",
    "update_skip": "Don't remind me again for this release",
    "update_closing": "Closing Tabletale to install the update...",
    "changelog_title": "What's new in Tabletale {version}", "update_no_notes": "No notes came with this version.",
}
ASSISTANTS = ("claude", "chatgpt", "gemini", "copilot", "openai", "anthropic")


def filled(key):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**{name: "9.9.9" for name in PLACEHOLDERS[key]})


@pytest.mark.parametrize("key", sorted(PLACEHOLDERS))
def test_every_update_message_exists_is_ascii_fills_exactly_its_placeholders_and_names_no_assistant(key):
    from app.messages import MESSAGES
    text = MESSAGES[key]
    found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}

    assert found == PLACEHOLDERS[key]
    assert text.isascii()
    assert filled(key).strip()
    assert not any(name in filled(key).casefold() for name in ASSISTANTS)


def test_every_update_or_changelog_message_in_the_table_is_ascii_text():
    from app.messages import MESSAGES
    keys = [k for k in MESSAGES if k.startswith(("update_", "changelog_"))]
    assert set(PLACEHOLDERS) <= set(keys)
    for key in keys:
        assert isinstance(MESSAGES[key], str) and MESSAGES[key].isascii(), key


def test_the_owner_worded_buttons_the_closing_line_and_the_changelog_title_are_exact():
    from app.messages import MESSAGES
    for key, text in EXACT.items():
        assert MESSAGES[key] == text, key


def test_the_progress_line_reads_x_mb_of_y_mb():
    from app.messages import MESSAGES
    assert MESSAGES["update_progress"].format(received="12.4", total="31.0") == "12.4 MB of 31.0 MB"


def test_the_offline_message_names_the_internet_and_the_mismatch_message_says_nothing_was_installed():
    from app.messages import MESSAGES
    assert "internet" in MESSAGES["update_offline"]
    assert "nothing was installed" in MESSAGES["update_mismatch"]


@pytest.mark.parametrize("key", FAILED_KEYS)
def test_every_failed_message_is_a_sentence_that_ends_with_a_next_step(key):
    from app.messages import MESSAGES
    text = MESSAGES[key]
    last_sentence = text.rstrip(".").split(". ")[-1].lower()
    assert text.endswith(".")
    assert "close" in last_sentence


def test_the_unfinished_message_names_both_versions():
    from app.messages import MESSAGES
    text = MESSAGES["update_unfinished"].format(version="0.2.0", current="0.1.0")
    assert "0.2.0" in text and "0.1.0" in text
