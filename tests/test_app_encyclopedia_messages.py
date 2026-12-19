import string

PLACEHOLDERS = {
    "shell_process_tab": set(), "shell_campaign_tab": set(), "encyclopedia_search": set(),
    "encyclopedia_back": set(), "encyclopedia_no_campaign": set(), "encyclopedia_empty": set(),
    "encyclopedia_unreadable": {"path"}, "encyclopedia_pick": set(), "encyclopedia_no_results": set(),
    "encyclopedia_hook_entry": {"seed", "status"}, "encyclopedia_session_entry": {"session", "summary"},
    "encyclopedia_kind": {"descriptor"}, "encyclopedia_aliases": {"aliases"},
    "encyclopedia_status": {"status"}, "encyclopedia_summary": {"summary"},
    "encyclopedia_first_seen": {"session"}, "encyclopedia_alignment_now": {"alignment"},
    "encyclopedia_alignment_history": set(), "encyclopedia_alignment_change": {"alignment", "session"},
    "encyclopedia_facts": set(), "encyclopedia_fact": {"text", "parts"},
    "encyclopedia_contradicts": {"text"}, "encyclopedia_links": set(),
    "encyclopedia_link": {"source", "relation", "target"}, "encyclopedia_trigger": {"trigger"},
    "encyclopedia_first_noted": {"session"}, "encyclopedia_last_changed": {"session"},
    "encyclopedia_about": set(), "encyclopedia_in_world_date": {"date"}, "encyclopedia_created": set(),
    "encyclopedia_updated": set(), "encyclopedia_session_fact": {"name", "text", "parts"},
    "encyclopedia_result_entity": {"name", "descriptor"}, "encyclopedia_result_fact": {"name", "text"},
    "encyclopedia_result_hook": {"seed"}, "encyclopedia_aligned_entry": {"entry", "alignment"},
    "encyclopedia_briefing_entry": set(), "encyclopedia_briefing_title": set(),
    "encyclopedia_briefing_sessions": set(), "encyclopedia_briefing_dated_session": {"session", "date"},
    "encyclopedia_briefing_cast": set(), "encyclopedia_briefing_hooks": set(),
    "shell_home_tab": set(), "shell_record_new": set(), "shell_record_resume": set(), "shell_record_show": set(),
    "shell_record_paused": set(),
    "encyclopedia_tab_all": set(), "encyclopedia_tab": {"name", "count"}, "encyclopedia_pcs": set(),
    "encyclopedia_npcs": set(), "encyclopedia_new_button": set(), "encyclopedia_new_title": set(),
    "encyclopedia_new_last": {"session"}, "encyclopedia_new_nothing": set(), "encyclopedia_linked_from": set(),
    "encyclopedia_tab_empty": set(), "encyclopedia_no_results_tab": set(),
    "home_no_campaign": set(), "home_party": set(), "home_dm": {"player"}, "home_plays": {"player", "character"},
    "home_party_unreadable": set(), "home_memory_unreadable": {"path"}, "home_story_empty": set(),
}
ASSISTANTS = ("claude", "chatgpt", "gemini", "copilot")
PREFIXES = ("shell_", "encyclopedia_", "home_")


def test_every_shell_encyclopedia_and_home_message_fills_exactly_its_placeholders_and_names_no_assistant():
    from app.messages import MESSAGES
    for key, expected in PLACEHOLDERS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == expected, key
        filled = text.format(**{name: "X" for name in expected})
        assert filled.strip(), key
        assert not [a for a in ASSISTANTS if a in filled.casefold()], key
    assert not [k for k in MESSAGES if k.startswith(PREFIXES) and k not in PLACEHOLDERS]


def test_the_group_hook_status_and_alignment_names_cover_every_kind_status_and_alignment():
    from app.messages import ALIGNMENT_NAMES, ENCYCLOPEDIA_GROUPS, HOOK_STATUS_NAMES
    from core.memory_store import ALIGNMENTS, HOOK_STATUSES, KINDS
    assert set(ENCYCLOPEDIA_GROUPS) == {*KINDS, "hook", "session"}
    assert set(HOOK_STATUS_NAMES) == set(HOOK_STATUSES)
    assert set(ALIGNMENT_NAMES) == set(ALIGNMENTS)
    for name in (*ENCYCLOPEDIA_GROUPS.values(), *HOOK_STATUS_NAMES.values(), *ALIGNMENT_NAMES.values()):
        assert name.strip()
        assert not [a for a in ASSISTANTS if a in name.casefold()]
    alignment_words = [name.casefold() for name in ALIGNMENT_NAMES.values()]
    assert len(set(alignment_words)) == len(alignment_words)
