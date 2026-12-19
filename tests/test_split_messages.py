import string

import pytest

PLACEHOLDERS = {
    "naming_split_line": {"speaker", "percent"}, "naming_split_button": set(), "resplit_help_split": set(),
    "voice_sample_no_match_split": {"person"},
}
POINT_TO_THE_BUTTON = ("naming_split_line", "voice_sample_no_match_split")
FORBIDDEN = ("my voice", "your voice", "you, the dm")


def filled(key):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**{name: "X" for name in PLACEHOLDERS[key]})


@pytest.mark.parametrize("key", sorted(PLACEHOLDERS))
def test_every_new_split_message_exists_fills_exactly_its_placeholders_names_no_assistant_and_never_calls_the_user_the_dm(
        key):
    from app.messages import MESSAGES
    text = MESSAGES[key]
    found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}

    assert found == PLACEHOLDERS[key]
    assert filled(key).strip()
    assert "claude" not in filled(key).casefold()
    assert not any(phrase in filled(key).casefold() for phrase in FORBIDDEN)


@pytest.mark.parametrize("key", POINT_TO_THE_BUTTON)
def test_a_line_that_asks_for_the_step_ends_on_the_split_further_button_and_never_the_process_tab(key):
    assert "press Split further" in filled(key)
    assert "Process tab" not in filled(key)
