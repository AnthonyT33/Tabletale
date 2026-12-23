import string

import pytest

PLACEHOLDERS = {
    "resplit_button": set(), "resplit_title": {"session"}, "resplit_count_label": set(),
    "resplit_help_import": set(), "resplit_help_live": set(), "resplit_help_unknown": set(),
    "resplit_start": set(), "resplit_confirm": {"low", "high"}, "resplit_bad_count": set(),
    "resplit_running": {"session"}, "resplit_stopping": set(),
    "resplit_done": {"session", "found", "low", "high"}, "resplit_done_plain": {"session"},
    "resplit_cancelled": set(), "resplit_failed": set(), "resplit_not_started": set(),
    "resplit_not_ready": set(), "resplit_no_token": set(), "resplit_model_unavailable": set(),
    "resplit_campaign_file": set(),
    "process_nothing_new": {"folder"},
    "voices_in_range": {"found", "low", "high"}, "voices_below": {"found", "low", "high"},
    "voices_above": {"found", "high"}, "voices_no_count": {"found"}, "voices_found": {"found"},
    "voices_unknown": set(), "voices_from_campaign": set(), "voices_from_resplit": set(),
    "voices_check": set(), "voices_naming_hint": set(),
    "engine_notes_heading": set(),
    "session_players_label": set(), "session_players_note": set(), "session_players_hint": set(),
    "session_players_not_set": set(), "session_players_bad": set(), "session_players_not_saved": set(),
    "session_players_audio_removed": set(), "session_players_result": {"players"},
    "session_players_result_dm": {"players"}, "voices_from_session": set(),
}
NAMES_THE_BUTTON = ("resplit_cancelled", "resplit_failed", "resplit_no_token", "resplit_model_unavailable",
                    "resplit_campaign_file")
NAMES_THE_SETUP_CHOICE = ("resplit_no_token", "resplit_model_unavailable")


def messages():
    from app.messages import MESSAGES
    return MESSAGES


@pytest.mark.parametrize("key", sorted(PLACEHOLDERS))
def test_every_new_message_exists_fills_exactly_its_placeholders_and_names_no_assistant(key):
    text = messages()[key]
    found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}

    assert found == PLACEHOLDERS[key]
    filled = text.format(**{name: "X" for name in PLACEHOLDERS[key]})
    assert filled.strip()
    assert "claude" not in filled.casefold()


def test_the_button_label_and_the_next_steps_in_the_error_messages_are_fixed():
    texts = messages()
    assert texts["resplit_button"] == "Re-split speakers…"
    for key in NAMES_THE_BUTTON:
        assert "Re-split speakers" in texts[key], key
    for key in NAMES_THE_SETUP_CHOICE:
        assert "Paste a new token or download the models again" in texts[key], key
    assert "Add a campaign" in texts["resplit_campaign_file"]
    assert "try again" in texts["resplit_not_started"].casefold()
    assert "Re-split speakers" in texts["voices_check"]
    assert "Re-split speakers" in texts["voices_naming_hint"]
    assert "Re-split speakers" in texts["process_nothing_new"]


def test_no_players_message_assumes_the_user_is_the_dungeon_master():
    texts = messages()
    keys = [key for key in PLACEHOLDERS if key.startswith("session_players") or key == "voices_from_session"]
    for key in keys:
        folded = " ".join(texts[key].split()).casefold()
        assert "you, the" not in folded and "counting you" not in folded, key
