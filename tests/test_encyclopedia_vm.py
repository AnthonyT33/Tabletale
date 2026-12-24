import dataclasses

import pytest
from encyclopedia_fakes import (AF_GUILD_PAGE, AF_INDEX, BF_BRIEFING, BF_CAST_AND_HOOKS, BRANN, BRIEFING_ENTRY,
                                EF_LANDING, INDEX, LANDING_TITLE, NO_RESULTS, PICK, S1_PAGE, S5, THORN,
                                THORNWICK_PAGE, VAEL, VAEL_PAGE, WARD, af_entities, bf_log, ef_entities, ef_log,
                                follow_by_text, h3, loaded, log_path, new_vm, open_by_text, row, session_ref,
                                write_af, write_bf, write_ef, write_log)
from memory_select_fakes import S1, S2, S3, S4, align, break_memory, ent, fct, write_store
from processing_fakes import snapshot

from core.memory_store import entity_toml

NO_CAMPAIGN = "Choose or create a campaign at the top to see its encyclopedia."
EMPTY = ("This campaign's encyclopedia is empty so far. To fill it in, press Build notes on the "
         "Process tab, or save your AI's reply in the AI hand-off window.")


def unreadable(path):
    return (f"Couldn't read the campaign memory file {path}, so the encyclopedia can't be shown. "
            "Fix or move that file, then open Campaign again.")


def assert_page(state, title, expected):
    assert state.title == title
    assert list(state.lines) == [text for text, _ in expected]
    assert list(state.line_links) == [target is not None for _, target in expected]


def assert_nothing_shown(state):
    assert state.entries == ()
    assert state.entry_links == ()
    assert state.lines == ()
    assert state.line_links == ()
    assert state.entry_alignments == ()
    assert state.line_alignments == ()
    assert state.title == ""
    assert state.page_empty == ""
    assert state.entries_empty == ""
    assert state.search_enabled is False
    assert state.back_enabled is False
    assert state.tabs == ()
    assert state.tab_dimmed == ()
    assert state.tab == 0
    assert state.selected == -1
    assert state.new_enabled is False


def broken_entity(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    return campaign, unreadable(break_memory(campaign))


def broken_log(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    path = log_path(campaign, S1)
    path.parent.mkdir(parents=True)
    path.write_text(f'session = "{S1}"\ncolour = "red"\n', encoding="utf-8")
    return campaign, unreadable(path)


def memory_is_a_file(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    campaign.mkdir(parents=True)
    (campaign / "memory").write_text("not a folder", encoding="utf-8")
    return campaign, unreadable(campaign / "memory")


def no_memory_folder(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    campaign.mkdir(parents=True)
    return campaign, EMPTY


def empty_entities_folder(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    (campaign / "memory" / "entities").mkdir(parents=True)
    return campaign, EMPTY


@pytest.mark.parametrize("make_campaign", [
    pytest.param(no_memory_folder, id="no-memory-folder"),
    pytest.param(empty_entities_folder, id="empty-entities-folder-and-no-log"),
    pytest.param(broken_entity, id="unreadable-entity-file"),
    pytest.param(broken_log, id="unreadable-log-file"),
    pytest.param(memory_is_a_file, id="memory-is-a-file"),
])
def test_a_campaign_with_nothing_to_show_gives_one_message_and_an_inert_screen_and_writes_nothing(
        tmp_path, make_campaign):
    campaign, message = make_campaign(tmp_path)
    before = snapshot(tmp_path)
    vm = new_vm()
    vm.load(campaign)
    assert vm.state().message == message
    assert_nothing_shown(vm.state())
    vm.set_query("vael")
    assert vm.state().entries == ()
    assert vm.state().entries_empty == ""
    assert snapshot(tmp_path) == before


def test_a_new_view_model_and_loading_no_campaign_both_say_to_choose_a_campaign(tmp_path):
    fresh = new_vm()
    assert fresh.state().message == NO_CAMPAIGN
    assert_nothing_shown(fresh.state())
    shown = loaded(write_ef(tmp_path))
    shown.load(None)
    assert shown.state() == fresh.state()


def test_a_campaign_with_only_a_log_entry_is_not_empty_and_lists_that_session(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    write_log(campaign, ef_log()[0])
    state = loaded(campaign).state()
    assert state.message == ""
    assert list(state.entries) == [BRIEFING_ENTRY[0], "Sessions", f"{S1}: Arrived in Thornwick."]
    assert state.entry_links == (True, False, True)
    assert state.title == LANDING_TITLE


def test_loading_the_fixture_campaign_lists_the_index_with_headings_not_clickable_and_opens_the_landing(tmp_path):
    campaign = write_ef(tmp_path)
    before = snapshot(tmp_path)
    state = loaded(campaign).state()
    assert state.message == ""
    assert list(state.entries) == [text for text, _ in INDEX]
    assert list(state.entry_links) == [target is not None for _, target in INDEX]
    assert state.title == LANDING_TITLE
    assert list(state.lines) == [text for text, _ in EF_LANDING]
    assert state.page_empty == ""
    assert state.back_enabled is False
    assert state.search_enabled is True
    assert snapshot(tmp_path) == before


def test_following_links_walks_from_page_to_page_and_back_returns_through_the_pages_just_left(tmp_path):
    vm = loaded(write_ef(tmp_path))
    open_by_text(vm, "Lord Vael — enemy")
    assert_page(vm.state(), "Lord Vael", VAEL_PAGE)
    assert vm.state().back_enabled is True

    follow_by_text(vm, "Lord Vael rules Thornwick")
    assert_page(vm.state(), "Thornwick", THORNWICK_PAGE)
    assert vm.state().back_enabled is True

    on_thornwick = vm.state()
    follow_by_text(vm, "Facts")
    assert vm.state() == on_thornwick

    follow_by_text(vm, "Lord Vael rules Thornwick")
    assert_page(vm.state(), "Lord Vael", VAEL_PAGE)

    vm.back()
    assert_page(vm.state(), "Thornwick", THORNWICK_PAGE)
    vm.back()
    assert_page(vm.state(), "Lord Vael", VAEL_PAGE)
    assert vm.state().back_enabled is True
    on_vael = vm.state()

    follow_by_text(vm, f"He fears the mill. ({S3}, party knows)")
    assert vm.state() == on_vael

    vm.back()
    assert vm.state().title == LANDING_TITLE
    assert vm.state().back_enabled is False
    on_landing = vm.state()
    vm.back()
    assert vm.state() == on_landing

    open_by_text(vm, "Lord Vael — enemy")

    follow_by_text(vm, f"He banned weapons. ({S1}, party knows)")
    assert_page(vm.state(), S1, S1_PAGE)
    follow_by_text(vm, "Bandits. (abandoned)")
    assert vm.state().title == "Bandits."
    follow_by_text(vm, f"First noted: {S1}")
    assert_page(vm.state(), S1, S1_PAGE)
    follow_by_text(vm, f"anna: She sells maps. ({S1}, party knows)")
    assert vm.state().title == "anna"


def test_picking_an_index_entry_opens_its_page_and_a_heading_does_nothing(tmp_path):
    vm = loaded(write_ef(tmp_path))
    before = vm.state()
    open_by_text(vm, "People")
    assert vm.state() == before
    open_by_text(vm, S2)
    assert vm.state().title == S2
    open_by_text(vm, "Ledger")
    assert vm.state().title == "Ledger"
    assert vm.state().back_enabled is True


@pytest.mark.parametrize("method", ["open_entry", "follow"])
@pytest.mark.parametrize("bad", [
    pytest.param(lambda rows: -1, id="negative"),
    pytest.param(lambda rows: rows, id="one-past-the-last-row"),
    pytest.param(lambda rows: True, id="boolean"),
    pytest.param(lambda rows: "1", id="text"),
])
def test_an_index_that_is_not_a_row_number_is_refused_and_leaves_the_screen_as_it_was(tmp_path, method, bad):
    vm = loaded(write_ef(tmp_path))
    open_by_text(vm, "Lord Vael — enemy")
    state = vm.state()
    rows = len(state.entries) if method == "open_entry" else len(state.lines)
    with pytest.raises(ValueError):
        getattr(vm, method)(bad(rows))
    assert vm.state() == state


def test_following_a_line_when_no_page_is_open_is_refused(tmp_path):
    vm = loaded(write_store(tmp_path / "data" / "Camp", [ent(THORN, "Thornwick")]))
    assert vm.state().title == ""
    before = vm.state()
    with pytest.raises(ValueError):
        vm.follow(0)
    assert vm.state() == before


def test_searching_lists_matches_as_you_type_keeps_the_open_page_and_a_blank_search_restores_the_index(tmp_path):
    vm = loaded(write_ef(tmp_path))
    vm.set_query("  THORN ")
    state = vm.state()
    assert state.query == "  THORN "
    assert list(state.entries) == ["People", "Lord Vael (person, NPC) — enemy", "Places", "Thornwick (place)"]
    assert state.entry_links == (False, True, False, True)

    vm.open_entry(1)
    assert_page(vm.state(), "Lord Vael", VAEL_PAGE)

    vm.set_query("mill key")
    state = vm.state()
    assert state.entries == ()
    assert state.entries_empty == NO_RESULTS
    assert state.title == "Lord Vael"

    vm.set_query("!!!")
    state = vm.state()
    assert list(state.entries) == [text for text, _ in INDEX]
    assert state.entries_empty == ""


def test_reloading_the_same_campaign_keeps_the_search_the_open_page_and_the_way_back(tmp_path):
    campaign = write_ef(tmp_path)
    entities = campaign / "memory" / "entities"
    vm = loaded(campaign)
    open_by_text(vm, "Lord Vael — enemy")
    follow_by_text(vm, "Lord Vael rules Thornwick")
    vm.set_query("vael")

    vael = next(e for e in ef_entities() if e.id == VAEL)
    fled = dataclasses.replace(vael, facts=(*vael.facts, fct("f5", "He fled.", S2)))
    (entities / f"{VAEL}.toml").write_bytes(entity_toml(fled).encode("utf-8"))
    mira = dataclasses.replace(vael, id="person-mira", name="Vaelith", aliases=(), alignment=(), facts=(),
                               links=(), summary="", status="")
    (entities / "person-mira.toml").write_bytes(entity_toml(mira).encode("utf-8"))

    vm.load(campaign)
    state = vm.state()
    assert state.query == "vael"
    assert list(state.entries) == ["People", "Lord Vael (person, NPC) — enemy", "Vaelith (person, NPC)"]
    assert state.title == "Thornwick"
    assert state.back_enabled is True

    (entities / f"{THORN}.toml").unlink()
    vm.load(campaign)
    state = vm.state()
    assert state.title == LANDING_TITLE
    assert state.page_empty == ""
    assert state.query == "vael"

    vm.open_entry(1)
    assert f"He fled. ({S2}, DM only)" in vm.state().lines


def test_loading_a_different_campaign_clears_the_search_and_opens_the_landing(tmp_path):
    first = write_ef(tmp_path, "One")
    second = write_ef(tmp_path, "Two")
    vm = loaded(first)
    open_by_text(vm, "Lord Vael — enemy")
    vm.set_query("vael")
    vm.load(second)
    state = vm.state()
    assert state.query == ""
    assert state.title == LANDING_TITLE
    assert state.page_empty == ""
    assert list(state.entries) == [text for text, _ in INDEX]
    assert state.back_enabled is False


def test_sync_reloads_only_when_the_campaign_differs_from_the_last_one_loaded(tmp_path):
    first = write_ef(tmp_path, "One")
    second = write_ef(tmp_path, "Two")
    vm = new_vm()
    assert vm.sync(first) is True
    assert list(vm.state().entries) == [text for text, _ in INDEX]

    before = vm.state()
    break_memory(first)
    assert vm.sync(first) is False
    assert vm.state() == before

    assert vm.sync(second) is True
    assert list(vm.state().entries) == [text for text, _ in INDEX]

    assert vm.sync(None) is True
    assert vm.state().message == NO_CAMPAIGN
    assert vm.sync(None) is False


def test_the_alignment_of_each_row_is_kept_beside_its_text_for_the_index_a_page_and_search_results(tmp_path):
    vm = loaded(write_af(tmp_path))
    state = vm.state()
    assert list(state.entries) == [text for text, _, _ in AF_INDEX]
    assert state.entry_alignments == tuple(alignment for _, _, alignment in AF_INDEX)

    open_by_text(vm, "The Guild \u2014 neutral")
    state = vm.state()
    assert list(state.lines) == [text for text, _, _ in AF_GUILD_PAGE]
    assert state.line_alignments == tuple(alignment for _, _, alignment in AF_GUILD_PAGE)

    vm.set_query("guild")
    state = vm.state()
    assert list(state.entries) == ["People", "Brann: Brann owes the Guild.", "Factions",
                                   "The Guild (faction) — neutral", "Quests", "Quest: The Guild calls in a debt."]
    assert state.entry_alignments == ("", "", "", "neutral", "", "")
    assert state.line_alignments == tuple(alignment for _, _, alignment in AF_GUILD_PAGE)

    vm.set_query("")
    assert vm.state().entry_alignments == tuple(alignment for _, _, alignment in AF_INDEX)


def test_reloading_follows_a_changed_alignment_in_the_index_and_in_a_newly_opened_page(tmp_path):
    campaign = write_af(tmp_path)
    entities = campaign / "memory" / "entities"
    vm = loaded(campaign)
    open_by_text(vm, "The Guild \u2014 neutral")
    guild_page = vm.state()

    brann, ward = (next(e for e in af_entities() if e.id == i) for i in (BRANN, WARD))
    changed = dataclasses.replace(brann, alignment=align(("ally", S1), ("enemy", S2)))
    (entities / f"{BRANN}.toml").write_bytes(entity_toml(changed).encode("utf-8"))
    unaligned = dataclasses.replace(ward, alignment=())
    (entities / f"{WARD}.toml").write_bytes(entity_toml(unaligned).encode("utf-8"))

    vm.load(campaign)
    state = vm.state()
    assert "Brann \u2014 enemy" in state.entries
    assert state.entry_alignments[state.entries.index("Brann \u2014 enemy")] == "enemy"
    assert state.entry_alignments[state.entries.index("Ward")] == ""
    assert (state.title, state.lines, state.line_alignments) == (
        guild_page.title, guild_page.lines, guild_page.line_alignments)

    open_by_text(vm, "Brann \u2014 enemy")
    state = vm.state()
    now = state.lines.index("Toward the party: enemy")
    assert state.line_alignments[now] == "enemy"


def assert_triples_page(state, title, expected):
    assert state.title == title
    assert list(state.lines) == [text for text, _, _ in expected]
    assert list(state.line_links) == [target is not None for _, target, _ in expected]
    assert state.line_alignments == tuple(alignment for _, _, alignment in expected)


def test_the_briefing_opens_from_the_first_entry_follows_links_and_back_and_is_left_out_of_search(tmp_path):
    vm = loaded(write_bf(tmp_path))
    state = vm.state()
    assert state.entries[0] == BRIEFING_ENTRY[0]
    assert state.entry_links[0] is True
    assert state.entry_alignments[0] == ""

    vm.open_entry(0)
    briefing = vm.state()
    assert_triples_page(briefing, "Previously on", BF_BRIEFING)

    follow_by_text(vm, "Ilsa \u2014 enemy")
    assert vm.state().title == "Ilsa"
    vm.back()
    assert vm.state() == briefing

    follow_by_text(vm, f"{S2}, 1st of Thaw")
    assert vm.state().title == S2

    vm.set_query("ilsa")
    assert BRIEFING_ENTRY[0] not in vm.state().entries
    assert vm.state().entries
    vm.set_query("")
    assert vm.state().entries[0] == BRIEFING_ENTRY[0]


def test_reloading_with_a_newer_session_moves_the_briefing_window_and_removing_every_log_drops_the_briefing(
        tmp_path):
    campaign = write_bf(tmp_path)
    vm = loaded(campaign)
    vm.open_entry(0)
    assert vm.state().title == "Previously on"

    newest = dataclasses.replace(bf_log()[0], session=S5, saved_at="2026-12-30T09:00:00", in_world_date="",
                                 summary="Fled the city.", created=(), updated=())
    write_log(campaign, newest)
    vm.load(campaign)
    assert_triples_page(vm.state(), "Previously on", [
        h3("Last sessions"),
        row(S3, session_ref(S3)),
        row(S4, session_ref(S4)), row("Ilsa struck back.", None),
        row(S5, session_ref(S5)), row("Fled the city.", None),
        *BF_CAST_AND_HOOKS])

    for path in (campaign / "memory" / "log").glob("*.toml"):
        path.unlink()
    vm.load(campaign)
    state = vm.state()
    assert state.title == ""
    assert state.lines == ()
    assert state.page_empty == PICK
    assert state.entries[0] == "People"
    assert state.entry_links[0] is False
    assert state.message == ""
