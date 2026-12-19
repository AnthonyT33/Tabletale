import pytest
from encyclopedia_fakes import (BF_BRIEFING, BRIEFING_ENTRY, GONE, HOOK_BA, HOOK_BB, HOOK_BC, HOOK_BE, ILSA_CLOAK,
                                ILSA_SECRET, VAEL, bf_log, bf_store, ef_log, ef_store, entity_ref, h3, hook_ref,
                                row, session_ref, triples)
from memory_select_fakes import S1, S2, ent, hk, store

BRIEFING = ("briefing", "")


def briefing_page(the_store, log, key=""):
    from app.encyclopedia_pages import PageRef, page_for
    return page_for(the_store, log, PageRef(BRIEFING[0], key))


def test_open_hooks_are_the_open_ones_most_recently_changed_first_with_ties_in_id_order():
    from core.memory_select import open_hooks
    assert [hook.id for hook in open_hooks(bf_store())] == [HOOK_BB, HOOK_BC, HOOK_BE, HOOK_BA]


EF_BRIEFING = [
    h3("Last sessions"),
    row(f"{S1}, 3rd of Frost", session_ref(S1)), row("Arrived in Thornwick.", None),
    row(S2, session_ref(S2)),
    h3("People and factions to remember"), row("Lord Vael — enemy", entity_ref(VAEL), "enemy"),
    h3("Quests afoot"), row("The mill hides a crypt.", hook_ref("hook-a")),
    row("Brings it back: When the party visits the mill.", None),
]

LOG_ONLY = [
    h3("Last sessions"),
    row(f"{S1}, 3rd of Frost", session_ref(S1)), row("Arrived in Thornwick.", None),
]


@pytest.mark.parametrize("the_store, log, expected", [
    pytest.param(bf_store(), bf_log(), BF_BRIEFING, id="last-three-sessions-oldest-first-cast-and-hooks"),
    pytest.param(ef_store(), ef_log(), EF_BRIEFING, id="two-sessions-one-cast-member-one-hook"),
    pytest.param(store(), ef_log()[:1], LOG_ONLY, id="only-a-session-leaves-no-other-section"),
])
def test_the_briefing_page_lists_the_last_sessions_the_people_and_factions_in_them_and_the_open_hooks(
        the_store, log, expected):
    found = briefing_page(the_store, log)
    assert found is not None
    assert found.title == "Previously on"
    assert triples(found.lines) == expected


def test_the_briefing_is_the_first_index_entry_only_when_there_is_a_log_and_only_the_empty_key_opens_it():
    from app.encyclopedia_pages import PageRef, index_lines, page_for
    first = index_lines(bf_store(), bf_log())
    assert triples(first)[0] == (*BRIEFING_ENTRY, "")
    assert triples(first)[1] == h3("People")

    one_hook = store([ent("person-x", "X")], [hk("hook-x", "Seed.", status="open")])
    assert not [line for line in index_lines(one_hook, ()) if line.target and line.target.kind == BRIEFING[0]]
    assert briefing_page(one_hook, ()) is None

    assert page_for(bf_store(), bf_log(), PageRef("briefing", "x")) is None


def test_the_briefing_holds_no_fact_no_unresolved_id_no_line_break_or_double_space_and_every_link_opens():
    from app.encyclopedia_pages import page_for
    the_store, log = bf_store(), bf_log()
    found = briefing_page(the_store, log)
    assert found is not None
    assert len(found.lines) == len(BF_BRIEFING)
    for line in found.lines:
        for forbidden in (ILSA_SECRET, ILSA_CLOAK, GONE, "\n", "  "):
            assert forbidden not in line.text, line
        if line.target is not None:
            assert page_for(the_store, log, line.target) is not None, line


def without_triggers(rows):
    return [r for r in rows if not r[0].startswith("Brings it back")]


@pytest.mark.parametrize("the_store, log, calls, expected", [
    pytest.param(bf_store(), bf_log(), [{"triggers": True}, {}], BF_BRIEFING, id="bf-with-triggers-and-by-default"),
    pytest.param(bf_store(), bf_log(), [{"triggers": False}], without_triggers(BF_BRIEFING),
                 id="bf-without-triggers"),
    pytest.param(ef_store(), ef_log(), [{"triggers": False}], without_triggers(EF_BRIEFING),
                 id="ef-without-triggers"),
    pytest.param(bf_store(), (), [{"triggers": True}, {"triggers": False}], [], id="no-log-gives-no-lines"),
])
def test_briefing_lines_are_the_briefing_pages_lines_with_the_trigger_lines_left_out_on_request(
        the_store, log, calls, expected):
    from app.encyclopedia_pages import briefing_lines
    for kwargs in calls:
        assert triples(briefing_lines(the_store, log, **kwargs)) == expected, kwargs


BRIEFING_HEADINGS = {"Last sessions", "People and factions to remember", "Quests afoot"}


@pytest.mark.parametrize("triggers", [True, False])
def test_only_the_three_briefing_section_headings_carry_the_heading_kind(triggers):
    from app.encyclopedia_pages import briefing_lines
    lines = briefing_lines(bf_store(), bf_log(), triggers=triggers)
    assert [line.kind for line in lines] == ["heading" if line.text in BRIEFING_HEADINGS else "" for line in lines]
    assert {line.text for line in lines if line.kind == "heading"} == BRIEFING_HEADINGS
    assert [line for line in lines if line.target is None and line.kind == ""]
