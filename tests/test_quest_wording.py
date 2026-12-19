import re
from pathlib import Path

import pytest
from handoff_fakes import KEY, MEMORY_OBJ, HandoffRig, fenced, reply
from memory_select_fakes import hk, write_store

REPO_ROOT = Path(__file__).resolve().parent.parent
OPEN_SEED = "The mill hides a crypt."
DONE_SEED = "A debt comes due."
QUEST_BODY = ("Quests offered to the party or already under way, promises made, threats gathering and "
              "mysteries still unsolved, each with where it stands now.")
STATUS_WORDS = ("open", "paid_off", "dropped")
DISPLAY_WORDS = ("afoot", "fulfilled", "abandoned")


def all_display_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from all_display_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from all_display_strings(item)


def display_tables():
    import app.messages as messages
    return {name: value for name, value in vars(messages).items()
            if isinstance(value, dict) and not name.startswith("_")}


def hooks_line():
    from core.memory_paste import MEMORY_INSTRUCTIONS
    lines = [line for line in MEMORY_INSTRUCTIONS.splitlines() if line.startswith('- "hooks":')]
    assert len(lines) == 1
    return lines[0]


def test_the_search_box_of_the_campaign_panel_asks_for_people_places_facts_and_quests(tmp_path):
    pytest.importorskip("PySide6")
    from qt_fakes import qt_application
    qt_application()
    from app.encyclopedia_panel import EncyclopediaPanel
    from app.encyclopedia_vm import EncyclopediaViewModel
    vm = EncyclopediaViewModel()
    vm.load(write_store(tmp_path / "Camp", (), (hk("hook-a", OPEN_SEED),)))
    panel = EncyclopediaPanel(vm)
    panel.show()

    assert panel.search.placeholderText() == "Search people, places, facts and quests"


def test_saving_a_reply_with_one_hook_says_quests_one_in_the_notice_and_never_plot_hooks(tmp_path):
    rig = HandoffRig(tmp_path)
    obj = {**MEMORY_OBJ, "hooks": [{"seed": OPEN_SEED, "trigger": "", "status": "open", "about": []}]}
    vm = rig.vm()
    vm.edit_paste(reply("NEW NOTES", fenced(obj)))
    vm.save_paste()

    notice = vm.state().notice

    assert (f"Campaign memory saved for {KEY} (new entries: 2, changed entries: 0, facts: 1, quests: 1)."
            in notice)
    assert "plot hook" not in notice.casefold()


def test_no_display_table_in_the_messages_module_says_plot_hook():
    tables = display_tables()
    strings = [text for table in tables.values() for text in all_display_strings(table)]
    assert {"MESSAGES", "HOOK_STATUS_NAMES"} <= set(tables)
    assert len(strings) > 100
    offenders = sorted(text[:60] for text in strings if "plot hook" in text.casefold())
    assert offenders == []


def test_the_hook_status_names_shown_to_users_are_afoot_fulfilled_and_abandoned():
    from app.messages import HOOK_STATUS_NAMES
    assert dict(HOOK_STATUS_NAMES) == {"open": "afoot", "paid_off": "fulfilled", "dropped": "abandoned"}


def test_a_handoff_built_with_the_shipped_prompt_calls_hooks_quests_everywhere_and_never_plot_hooks(tmp_path):
    from core.handoff import MEMORY_SO_FAR_INTRO
    from core.handoff_files import handoff_text
    campaign = write_store(tmp_path / "Camp", (), (hk("hook-open", OPEN_SEED),
                                                   hk("hook-done", DONE_SEED, status="paid_off")))
    session = campaign / "sessions" / "s1"
    session.mkdir(parents=True)
    (session / "transcript.md").write_text("# T\n[00:00:01] **Ann:** hi\n", encoding="utf-8")

    text = handoff_text(session, campaign, REPO_ROOT, {})

    assert f"### Quests afoot\n\n- {OPEN_SEED}" in text
    assert DONE_SEED not in text
    assert "the quests still afoot" in MEMORY_SO_FAR_INTRO
    assert MEMORY_SO_FAR_INTRO in text
    assert f"\n## Quests afoot\n{QUEST_BODY}\n" in text
    assert "## Quests and hooks" not in text
    assert "Open plot hooks" not in text
    assert "plot hook" not in text.casefold()


def test_the_hooks_instruction_describes_quests_and_names_every_field_of_a_hook():
    line = hooks_line()
    assert "quest" in line
    for field in ("seed", "trigger", "status", "about"):
        assert f'"{field}"' in line


def test_the_hooks_instruction_still_asks_the_ai_for_the_stored_status_values():
    from core.memory_store import HOOK_STATUSES
    line = hooks_line()
    assert tuple(HOOK_STATUSES) == STATUS_WORDS
    for status in HOOK_STATUSES:
        assert re.search(rf"\b{status}\b", line)


def test_the_instructions_never_put_a_display_word_in_double_quotes_as_a_status_to_return():
    from core.memory_paste import MEMORY_INSTRUCTIONS
    for word in DISPLAY_WORDS:
        assert f'"{word}"' not in MEMORY_INSTRUCTIONS
