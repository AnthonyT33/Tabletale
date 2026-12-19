from encyclopedia_fakes import (ASH, EF_LANDING, LANDING_TITLE, PICK, THORN, follow_by_text, loaded, open_by_text,
                                write_ef, write_log)
from memory_select_fakes import S1, S3, break_memory, ent, write_store

from core.memory_store import LogEntry

THORNWICK, VAEL_TITLE, ZOE_TITLE, HOOK_A_TITLE = "Thornwick", "Lord Vael", "Zoë", "The mill hides a crypt."
RULES = "Lord Vael rules Thornwick"
DISTRUSTS = "Zoë distrusts Lord Vael"
ALL, PEOPLE, PLACES, QUESTS, SESSIONS = 0, 1, 2, 6, 7
ROW_THORNWICK, ROW_LEDGER = 6, 10

FOLLOW_WALK = [
    (LANDING_TITLE, 0, "", -1),
    (THORNWICK, PLACES, "", 0),
    (VAEL_TITLE, PEOPLE, "", 4),
    (ZOE_TITLE, PEOPLE, "", 1),
    (S1, SESSIONS, "", 1),
    (THORNWICK, ALL, "", 6),
    (THORNWICK, ALL, "zoe", -1),
    (VAEL_TITLE, ALL, "zoe", 2),
    (THORNWICK, ALL, "", 6),
    (HOOK_A_TITLE, QUESTS, "the mill", 0),
    (VAEL_TITLE, PEOPLE, "", 4),
]
BACK_WALK = [
    (HOOK_A_TITLE, QUESTS, 2),
    (THORNWICK, PLACES, 0),
    (VAEL_TITLE, PEOPLE, 4),
    (THORNWICK, PLACES, 0),
    (S1, SESSIONS, 1),
    (ZOE_TITLE, PEOPLE, 1),
    (VAEL_TITLE, PEOPLE, 4),
    (THORNWICK, PLACES, 0),
    (LANDING_TITLE, PLACES, -1),
]


def where(vm):
    state = vm.state()
    return (state.title, state.tab, state.query, state.selected)


def follow_walk(vm):
    """Drive the fixed walk and return where the screen was after each step."""
    seen = [where(vm)]
    vm.set_tab(PLACES)
    vm.open_entry(0)
    seen.append(where(vm))
    follow_by_text(vm, RULES)
    seen.append(where(vm))
    follow_by_text(vm, DISTRUSTS)
    seen.append(where(vm))
    follow_by_text(vm, f"First seen: {S1}")
    seen.append(where(vm))
    vm.set_tab(ALL)
    follow_by_text(vm, THORNWICK)
    seen.append(where(vm))
    vm.set_query("zoe")
    seen.append(where(vm))
    follow_by_text(vm, RULES)
    seen.append(where(vm))
    follow_by_text(vm, RULES)
    seen.append(where(vm))
    vm.set_query("the mill")
    vm.set_tab(QUESTS)
    vm.open_entry(0)
    seen.append(where(vm))
    follow_by_text(vm, "Lord Vael \u2014 enemy")
    seen.append(where(vm))
    return seen


def test_the_selected_row_is_the_first_one_whose_target_is_the_open_page_or_none(tmp_path):
    vm = loaded(write_ef(tmp_path))
    assert vm.state().selected == -1
    vm.open_entry(ROW_THORNWICK)
    assert vm.state().selected == ROW_THORNWICK
    vm.set_tab(PLACES)
    assert vm.state().selected == 0
    vm.set_tab(PEOPLE)
    assert vm.state().selected == -1

    vm.set_query("thorn")
    assert (vm.state().tab, vm.state().selected) == (ALL, 3)

    vm.open_entry(1)
    assert vm.state().title == VAEL_TITLE
    vm.set_query("he")
    state = vm.state()
    assert state.entries[0] == "People"
    assert len(state.entries) == 4
    assert all(text.startswith("Lord Vael: ") for text in state.entries[1:])
    assert state.selected == 1


def test_following_a_link_switches_tab_only_when_the_pages_row_is_not_visible_and_clears_the_search_to_show_it(
        tmp_path):
    assert follow_walk(loaded(write_ef(tmp_path))) == FOLLOW_WALK


def test_following_a_line_with_no_link_changes_nothing_even_when_the_open_pages_row_is_hidden_by_the_search(tmp_path):
    vm = loaded(write_ef(tmp_path))
    vm.set_tab(PLACES)
    vm.open_entry(0)
    assert vm.state().title == THORNWICK
    vm.set_query("zoe")
    before = vm.state()
    assert (before.query, before.selected) == ("zoe", -1)

    follow_by_text(vm, "Kind: place")

    assert vm.state() == before


def test_going_back_reveals_the_page_it_returns_to_in_the_same_way(tmp_path):
    vm = loaded(write_ef(tmp_path))
    follow_walk(vm)
    seen = []
    for _ in BACK_WALK:
        vm.back()
        state = vm.state()
        seen.append((state.title, state.tab, state.selected))
    assert seen == BACK_WALK
    assert vm.state().back_enabled is False


def test_going_back_to_the_briefing_switches_to_the_all_tab_and_selects_its_row(tmp_path):
    vm = loaded(write_ef(tmp_path))
    vm.open_entry(0)
    vm.set_tab(PEOPLE)
    follow_by_text(vm, "Lord Vael \u2014 enemy")
    assert (vm.state().title, vm.state().tab, vm.state().selected) == (VAEL_TITLE, PEOPLE, 4)
    vm.back()
    assert (vm.state().title, vm.state().tab, vm.state().selected) == ("Previously on", ALL, 0)


def test_the_way_back_holds_twenty_pages_and_drops_the_oldest_beyond_that(tmp_path):
    vm = loaded(write_ef(tmp_path))
    assert vm.state().title == LANDING_TITLE
    for i in range(21):
        vm.open_entry(ROW_THORNWICK if i % 2 == 0 else ROW_LEDGER)
    assert vm.state().title == THORNWICK
    for _ in range(20):
        assert vm.state().back_enabled is True
        vm.back()
    assert vm.state().back_enabled is False
    assert vm.state().title == THORNWICK
    last = vm.state()
    vm.back()
    assert vm.state() == last


def test_opening_the_page_that_is_already_open_pushes_nothing_and_so_does_the_landing_button_on_the_landing(
        tmp_path):
    vm = loaded(write_ef(tmp_path))
    vm.open_entry(ROW_THORNWICK)
    vm.open_entry(ROW_THORNWICK)
    vm.back()
    assert vm.state().title == LANDING_TITLE
    assert vm.state().back_enabled is False

    fresh = loaded(write_ef(tmp_path, "Two"))
    before = fresh.state()
    fresh.open_new()
    assert fresh.state().back_enabled is False
    assert fresh.state() == before


def test_a_same_campaign_reload_keeps_the_pruned_way_back_but_a_new_campaign_or_a_message_clears_it(tmp_path):
    first = write_ef(tmp_path, "One")
    second = write_ef(tmp_path, "Two")
    vm = loaded(first)
    vm.set_tab(PLACES)
    vm.open_entry(0)
    follow_by_text(vm, RULES)
    follow_by_text(vm, DISTRUSTS)
    assert (vm.state().title, vm.state().tab) == (ZOE_TITLE, PEOPLE)

    (first / "memory" / "entities" / f"{THORN}.toml").unlink()
    vm.load(first)
    state = vm.state()
    assert (state.title, state.tab, state.back_enabled) == (ZOE_TITLE, PEOPLE, True)
    vm.back()
    assert vm.state().title == VAEL_TITLE
    vm.back()
    assert vm.state().title == LANDING_TITLE
    assert vm.state().back_enabled is False

    vm.load(second)
    state = vm.state()
    assert (state.title, state.tab, state.query, state.back_enabled) == (LANDING_TITLE, ALL, "", False)

    vm.load(first)
    open_by_text(vm, "Ledger")
    assert vm.state().back_enabled is True
    broken = break_memory(first)
    vm.load(first)
    assert vm.state().message != ""
    broken.unlink()
    vm.load(first)
    state = vm.state()
    assert (state.message, state.title, state.back_enabled) == ("", LANDING_TITLE, False)


def test_the_landing_opens_on_load_reopens_from_its_button_and_follows_the_log_on_reload(tmp_path):
    campaign = write_ef(tmp_path)
    vm = loaded(campaign)
    state = vm.state()
    assert state.title == LANDING_TITLE
    assert list(state.lines) == [text for text, _ in EF_LANDING]
    assert list(state.line_links) == [target is not None for _, target in EF_LANDING]
    assert state.page_empty == ""
    assert state.new_enabled is True

    vm.open_entry(ROW_THORNWICK)
    vm.open_new()
    assert vm.state().title == LANDING_TITLE
    assert vm.state().back_enabled is True
    vm.back()
    assert vm.state().title == THORNWICK

    vm.open_new()
    newer = LogEntry(session=S3, saved_at="2026-12-16T09:00:00", in_world_date="", summary="", created=(ASH,),
                     updated=(), facts=(), hooks=(), rejected=())
    write_log(campaign, newer)
    vm.load(campaign)
    state = vm.state()
    assert state.title == LANDING_TITLE
    assert list(state.lines) == [f"Last session: {S3}", "New entries", "Ash Court"]


def test_a_campaign_with_entries_but_no_log_has_no_landing_and_its_button_is_off(tmp_path):
    vm = loaded(write_store(tmp_path / "data" / "Solo", [ent(THORN, "Thornwick")]))
    state = vm.state()
    assert state.title == ""
    assert state.page_empty == PICK
    assert state.new_enabled is False
    vm.open_new()
    assert vm.state() == state
