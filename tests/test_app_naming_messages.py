import string

PLACEHOLDERS = {
    "naming_button": set(), "naming_title": {"session"}, "naming_intro": set(),
    "naming_talk": {"minutes"}, "naming_matched": {"name", "percent"}, "naming_not_matched": set(),
    "naming_unnamed": set(), "naming_new": set(), "naming_music": set(), "naming_same_as": {"title"},
    "naming_new_prompt": set(), "naming_bad_name": set(),
    "naming_same_as_unnamed": {"title", "target"}, "naming_save_confirm": {"names"},
    "naming_save_confirm_none": set(), "naming_save_write_failed": {"folder"},
    "naming_discard_confirm": set(), "naming_play": set(), "naming_clip_failed": set(),
    "naming_unreadable": set(), "naming_voiceprints_unreadable": set(), "naming_no_voices": set(),
    "naming_saving": set(), "naming_saved": {"folder"}, "naming_save_stopped": set(),
    "naming_notes_unreadable": set(), "naming_campaign_file": set(),
    "naming_character_voice": {"player", "character"},
    "naming_save_confirm_voices": {"names", "characters"}, "naming_none_listed": set(),
    "naming_voice_link_failed": set(),
    "naming_own_voice": set(),
    "naming_memory_unreadable": {"path"}, "naming_same_player_hint": {"titles"},
    "naming_name_placeholder": set(),
    "naming_player_label": set(), "naming_character_label": set(), "naming_character_placeholder": set(),
    "naming_stop": set(), "naming_character_without_player": {"title", "character"},
    "naming_clip_position": {"number", "count"},
    "naming_mic_title": set(), "naming_mic_from_settings": set(), "naming_mic_set": set(),
    "naming_mic_note": set(), "naming_mic_clip_failed": set(),
}
REMOVED = ("naming_as_character", "naming_new_character", "naming_new_character_prompt", "naming_bad_character")
AFTER_A_RELABEL = ("naming_save_stopped", "naming_notes_unreadable", "naming_campaign_file")


def test_every_naming_message_exists_fills_exactly_its_placeholders_and_names_no_assistant():
    from app.messages import MESSAGES
    for key, expected in PLACEHOLDERS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == expected, key
        filled = text.format(**{name: "X" for name in expected})
        assert filled.strip(), key
        assert "claude" not in filled.casefold(), key


def test_the_naming_wording_the_screen_depends_on_is_fixed():
    from app.messages import MESSAGES
    assert MESSAGES["naming_music"] == "Music / noise"
    assert MESSAGES["naming_button"] == "Name the voices"
    assert MESSAGES["naming_player_label"] == "Player"
    assert MESSAGES["naming_character_label"] == "Plays character"
    for key in ("naming_save_confirm", "naming_save_confirm_none"):
        assert "this PC" in MESSAGES[key], key
    for key in AFTER_A_RELABEL:
        assert "press Name the voices, then Save again" in MESSAGES[key], key
        assert "Carry on processing" not in MESSAGES[key], key


def test_the_naming_wording_tells_the_dm_a_name_can_be_picked_or_typed():
    from app.messages import MESSAGES
    intro = MESSAGES["naming_intro"]
    assert intro.startswith("Press Play to hear each voice, then pick a name from the list or type a new one.")
    assert "remembered on this PC" in intro
    assert MESSAGES["naming_name_placeholder"] == "Type a player's name"


def test_the_new_character_popup_wording_is_gone():
    from app.messages import MESSAGES
    for key in REMOVED:
        assert key not in MESSAGES, key


def test_the_microphone_wording_never_assumes_who_is_at_the_microphone():
    from app.messages import MESSAGES
    for key in (k for k in PLACEHOLDERS if k.startswith("naming_mic_")):
        text = MESSAGES[key]
        assert "DM" not in text, key
        assert "dungeon master" not in text.casefold(), key
        assert "your voice" not in text.casefold(), key
