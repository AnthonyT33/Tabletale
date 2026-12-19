import string

import pytest

PLACEHOLDERS = {
    "voice_sample_button": set(), "voice_sample_title": set(), "voice_sample_person_label": set(),
    "voice_sample_file_label": set(), "voice_sample_choose": set(), "voice_sample_save": set(),
    "voice_sample_help": {"seconds"}, "voice_sample_none": set(), "voice_sample_saved": {"person"},
    "voice_sample_unreadable": set(), "voice_sample_wrong_type": set(), "voice_sample_no_file": set(),
    "voice_sample_no_person": set(), "voice_sample_decode_failed": set(), "voice_sample_no_audio": set(),
    "voice_sample_too_short": {"seconds"}, "voice_sample_save_failed": set(),
    "voice_sample_matched": {"person", "speaker"}, "voice_sample_matched_renamed": {"speaker"},
    "voice_sample_no_match": {"person"},
    "voice_sample_no_speech": {"person"}, "voice_sample_unreadable_run": set(), "voice_sample_failed": set(),
    "naming_matched_sample": set(),
}
DIALOG_ERRORS = ("voice_sample_unreadable", "voice_sample_wrong_type", "voice_sample_no_file",
                 "voice_sample_no_person", "voice_sample_decode_failed", "voice_sample_no_audio",
                 "voice_sample_too_short", "voice_sample_save_failed")
NEXT_STEP_WORDS = ("Choose", "Pick", "Check", "Save it again", "press Save")
RESULT_LINES_THAT_POINT_TO_RESPLIT = ("voice_sample_no_match", "voice_sample_no_speech",
                                      "voice_sample_unreadable_run", "voice_sample_failed")
FORBIDDEN = ("my voice", "your voice", "you, the dm")


def messages():
    from app.messages import MESSAGES
    return MESSAGES


def filled(key):
    return messages()[key].format(**{name: "X" for name in PLACEHOLDERS[key]})


@pytest.mark.parametrize("key", sorted(PLACEHOLDERS))
def test_every_new_message_exists_fills_exactly_its_placeholders_names_no_assistant_and_never_calls_the_user_the_dm(
        key):
    text = messages()[key]
    found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}

    assert found == PLACEHOLDERS[key]
    assert filled(key).strip()
    assert "claude" not in filled(key).casefold()
    assert not any(phrase in filled(key).casefold() for phrase in FORBIDDEN)


@pytest.mark.parametrize("key", DIALOG_ERRORS)
def test_every_error_in_the_sample_dialog_names_a_next_step(key):
    assert any(word in filled(key) for word in NEXT_STEP_WORDS), filled(key)


@pytest.mark.parametrize("key", RESULT_LINES_THAT_POINT_TO_RESPLIT)
def test_a_result_line_that_asks_for_action_names_the_re_split_button(key):
    assert "Re-split speakers" in filled(key)
