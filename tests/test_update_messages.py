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
    "update_menu_check": set(), "update_menu_startup": set(), "update_checking_title": set(),
    "update_none_title": set(), "update_none": {"current"}, "update_check_failed_title": set(),
    "update_check_offline": set(), "update_check_server": set(), "update_startup_not_saved": set(),
}
FAILED_KEYS = ("update_offline", "update_server", "update_mismatch", "update_disk", "update_launch_failed",
               "update_busy")
EXACT = {
    "update_button": "Update", "update_later": "Remind me later",
    "update_skip": "Don't remind me again for this release",
    "update_closing": "Closing Tabletale to install the update...",
    "changelog_title": "What's new in Tabletale {version}", "update_no_notes": "No notes came with this version.",
    "update_menu_check": "Check for updates",
    "update_menu_startup": "Check for updates when Tabletale starts",
    "update_checking_title": "Checking for updates...",
    "update_none_title": "Tabletale is up to date",
    "update_none": "You have {current}. There is no newer version.",
    "update_check_failed_title": "Couldn't check for updates",
    "update_check_offline": "Tabletale couldn't reach the update site. Check your internet connection, then open "
                            "Setup and choose Check for updates.",
    "update_check_server": "The update site didn't give a usable answer, so Tabletale can't tell if there's a newer "
                           "version. Try again later: open Setup and choose Check for updates.",
    "update_startup_not_saved": "Couldn't change the update setting. Check you can save files in the app's settings "
                                "folder, then try again.",
    "update_offline": "The update couldn't be downloaded. Check your internet connection, then open Setup and choose "
                      "Check for updates.",
    "update_server": "The update site isn't answering right now, so nothing was downloaded. Try again later: open "
                     "Setup and choose Check for updates.",
    "update_mismatch": "The download was damaged, so nothing was installed. To download it again, open Setup and "
                       "choose Check for updates.",
    "update_disk": "The update couldn't be saved on this PC, so nothing was installed. Free up some disk space, then "
                   "open Setup and choose Check for updates.",
    "update_launch_failed": "The installer couldn't be started, so nothing was installed. To try again, open Setup "
                            "and choose Check for updates.",
    "update_busy": "Tabletale is busy recording or processing, so it can't update now. When that's done, open Setup "
                   "and choose Check for updates.",
    "update_unfinished": "Tabletale wasn't updated to {version}, so you still have {current}. Your campaigns are safe. "
                         "To try again, close any other Tabletale windows, then open Setup and choose Check for "
                         "updates.",
}
ENDS_WITH_THE_MENU_STEP = FAILED_KEYS + ("update_unfinished", "update_check_offline", "update_check_server")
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


def test_the_pinned_update_wording_is_exact():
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


@pytest.mark.parametrize("key", ENDS_WITH_THE_MENU_STEP)
def test_every_message_that_asks_for_another_try_ends_by_naming_the_menu_entry(key):
    from app.messages import MESSAGES
    assert MESSAGES[key].endswith("open Setup and choose Check for updates.")


def test_the_unfinished_message_names_both_versions():
    from app.messages import MESSAGES
    text = MESSAGES["update_unfinished"].format(version="0.2.0", current="0.1.0")
    assert "0.2.0" in text and "0.1.0" in text
