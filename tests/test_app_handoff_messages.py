import string

PLACEHOLDERS = {
    "handoff_button": set(), "handoff_title": {"session"}, "handoff_session_tab": set(),
    "handoff_campaign_tab": set(), "handoff_notes_label": set(), "handoff_notes_save": set(),
    "handoff_notes_saved": set(), "handoff_notes_unreadable": {"session"},
    "handoff_notes_failed": {"folder"}, "handoff_assistant_label": set(),
    "handoff_other_name": set(), "handoff_other_guide": set(), "handoff_copy": set(),
    "handoff_copied": set(), "handoff_copied_file_failed": {"path"},
    "handoff_copy_failed": {"folder"}, "handoff_clipboard_failed": {"path"},
    "handoff_paste_label": set(), "handoff_paste_save": set(), "handoff_paste_saved": {"backup"},
    "handoff_paste_saved_first": set(), "handoff_paste_empty": set(),
    "handoff_paste_unchanged": set(), "handoff_paste_failed": {"folder"},
    "handoff_prompt_label": set(), "handoff_prompt_save": set(), "handoff_prompt_reset": set(),
    "handoff_prompt_saved": set(), "handoff_prompt_empty": set(),
    "handoff_prompt_failed": {"folder"}, "handoff_prompt_unreadable": {"path"},
    "handoff_reset_confirm": set(), "handoff_reset_done": set(), "handoff_discard_confirm": set(),
    "handoff_setting_failed": set(),
    "handoff_paste_notes_none": set(), "handoff_memory_none": set(),
    "handoff_memory_saved": {"session", "created", "updated", "facts", "hooks"},
    "handoff_memory_skipped": {"count", "path"}, "handoff_memory_unchanged": {"session"},
    "handoff_memory_unreadable": set(), "handoff_memory_file_unusable": {"path"},
    "handoff_memory_session_saved": {"session"}, "handoff_memory_party_failed": set(),
    "handoff_memory_failed": {"folder"},
}
ASSISTANTS = ("claude", "chatgpt", "gemini", "copilot")


def test_every_hand_off_message_fills_exactly_its_placeholders_and_names_no_assistant():
    from app.messages import MESSAGES
    for key, expected in PLACEHOLDERS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == expected, key
        filled = text.format(**{name: "X" for name in expected})
        assert filled.strip(), key
        assert not [a for a in ASSISTANTS if a in filled.casefold()], key
    assert not [k for k in MESSAGES if k.startswith("handoff_") and k not in PLACEHOLDERS]


def test_the_hand_off_wording_the_screen_depends_on_is_fixed():
    from app.messages import MESSAGES
    assert MESSAGES["handoff_copy"] == "Copy for your AI"
    assert "Paste your AI's updated notes" in MESSAGES["handoff_paste_label"]
    assert MESSAGES["handoff_prompt_reset"] == "Reset to default"
    assert "for_ai.md" in MESSAGES["handoff_other_guide"]
    assert "Updated campaign notes" in MESSAGES["handoff_other_guide"]
    assert "attach" in MESSAGES["handoff_clipboard_failed"].casefold()
    assert "{path}" in MESSAGES["handoff_clipboard_failed"]
    from core.memory_paste import BEGIN_MARKER, END_MARKER
    assert BEGIN_MARKER in MESSAGES["handoff_memory_none"]
    assert END_MARKER in MESSAGES["handoff_memory_none"]
