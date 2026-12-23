import string

import pytest

ASSISTANTS = ("claude", "chatgpt", "gemini", "copilot")


@pytest.mark.parametrize("key, placeholders", [
    ("auto_process_label", set()),
    ("auto_process_tip", set()),
    ("auto_process_not_saved", set()),
    ("auto_process_running", {"session"}),
    ("auto_process_problem", {"session"}),
    ("auto_process_empty", {"session"}),
])
def test_each_new_message_fills_exactly_its_placeholders_and_names_no_assistant(key, placeholders):
    from app.messages import MESSAGES
    message = MESSAGES[key]
    assert {name for _, name, _, _ in string.Formatter().parse(message) if name is not None} == placeholders
    filled = message.format(**dict.fromkeys(placeholders, "X"))
    assert filled.strip()
    assert not [a for a in ASSISTANTS if a in filled.casefold()]
    if key == "auto_process_tip":
        # A plain tooltip does not wrap, so the three sentences carry their own line breaks.
        assert len(filled.split("\n")) == 3
