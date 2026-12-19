import pytest
from encyclopedia_fakes import (AF_BRANN, AF_CATO, ANNA, DAX, HOOK_A, HOOK_B, HOOK_C, INDEX, NO_RESULTS,
                                NO_RESULTS_TAB, S1_ENTRY, S2_ENTRY, TAB_EMPTY, THORN, VAEL, ZOE, af_log, af_store,
                                bf_log, bf_store, ef_log, ef_store, entity_ref, h, h3, hook_ref, loaded, new_vm,
                                pairs, row, triples, write_bf, write_ef)
from memory_select_fakes import S1, S2, ent, fct, hk, store

ALL, PEOPLE, PLACES, FACTIONS, ITEMS, THREADS, QUESTS, SESSIONS = range(8)


def sx_store():
    entities = [ent("place-z", "alpha", summary="x", facts=(fct("z1", "x three", S1),)),
                ent("person-a", "Bravo", summary="x", facts=(fct("p2", "x two", S2), fct("p1", "x one", S1))),
                ent("item-m", "alpha", summary="x")]
    hooks = [hk("hook-b", "x b"), hk("hook-a", "X b"), hk("hook-c", "x a")]
    return store(entities, hooks)


def sx_hits(the_store):
    from core.memory_search import SearchIndex
    return SearchIndex(the_store).find("x")


def entity_row(the_store, entity_id):
    from app.encyclopedia_pages import result_lines
    from core.memory_search import Hit
    (line,) = result_lines(the_store, [Hit("entity", entity_id, None)])
    return (line.text, ("entity", entity_id))


def tab_lines(the_store, log, tab, hits=None):
    from app.encyclopedia_tabs import tab_lines as lines_of
    return lines_of(the_store, log, tab, hits)


def test_tab_counts_are_the_rows_each_category_lists_with_all_their_sum_and_a_zero_tab_is_dimmed(tmp_path):
    from app.encyclopedia_tabs import tab_counts
    assert tab_counts(ef_store(), ef_log()) == (12, 3, 1, 1, 1, 1, 3, 2)
    assert tab_counts(bf_store(), bf_log()) == (17, 6, 1, 1, 0, 0, 5, 4)

    assert loaded(write_ef(tmp_path)).state().tabs == (
        "All (12)", "People (3)", "Places (1)", "Factions (1)", "Items (1)", "Plot threads (1)", "Quests (3)",
        "Sessions (2)")
    state = loaded(write_bf(tmp_path / "bf")).state()
    assert state.tabs == ("All (17)", "People (6)", "Places (1)", "Factions (1)", "Items (0)",
                          "Plot threads (0)", "Quests (5)", "Sessions (4)")
    assert state.tab_dimmed == (False, False, False, False, True, True, False, False)


HOOK_ROWS = [("a debt comes due. (fulfilled)", hook_ref(HOOK_C)), ("Bandits. (abandoned)", hook_ref(HOOK_B)),
             ("The mill hides a crypt. (afoot)", hook_ref(HOOK_A))]


@pytest.mark.parametrize("make, tab, expected", [
    pytest.param(lambda: (ef_store(), ef_log()), "all", [
        row(text, target, "enemy" if text == "Lord Vael \u2014 enemy" else "") for text, target in INDEX],
        id="all-is-the-whole-index-unsplit"),
    pytest.param(lambda: (ef_store(), ef_log()), "person", [
        h3("Player characters"), row("Zoë", entity_ref(ZOE)),
        h3("Non-player characters"), row("anna", entity_ref(ANNA)),
        row("Lord Vael \u2014 enemy", entity_ref(VAEL), "enemy")], id="player-characters-first-then-the-rest"),
    pytest.param(lambda: (bf_store(), bf_log()), "person", [
        h3("Player characters"), row("Pip", entity_ref("person-pip")),
        h3("Non-player characters"),
        row("bo \u2014 neutral", entity_ref("person-bo"), "neutral"),
        row("Dirk \u2014 ally", entity_ref("person-dirk"), "ally"),
        row("Hana", entity_ref("person-hana")),
        row("Ilsa \u2014 enemy", entity_ref("person-ilsa"), "enemy"),
        row("Old Tom", entity_ref("person-tom"))], id="source-order-inside-each-sub-heading"),
    pytest.param(lambda: (af_store(), af_log()), "person", [
        h3("Non-player characters"), AF_BRANN, AF_CATO, row("Dax \u2014 ally", entity_ref(DAX))],
        id="no-player-characters-so-no-sub-heading"),
    pytest.param(lambda: (ef_store(), ef_log()), "place", [row("Thornwick", entity_ref(THORN))],
                 id="a-category-tab-has-no-group-heading"),
    pytest.param(lambda: (ef_store(), ef_log()), "hook", [row(t, tgt) for t, tgt in HOOK_ROWS],
                 id="quests-in-index-order"),
    pytest.param(lambda: (ef_store(), ef_log()), "session", [row(*S2_ENTRY), row(*S1_ENTRY)],
                 id="sessions-newest-first"),
    pytest.param(lambda: (bf_store(), bf_log()), "item", [], id="an-empty-category-has-no-rows"),
])
def test_a_tab_lists_its_category_rows_with_no_query_and_only_the_people_tab_is_split(make, tab, expected):
    the_store, log = make()
    assert triples(tab_lines(the_store, log, tab)) == expected


def test_grouped_search_in_all_follows_the_group_order_with_a_heading_each_and_a_category_tab_narrows_it():
    from app.encyclopedia_tabs import tab_counts
    the_store = sx_store()
    hits = sx_hits(the_store)
    bravo, place, item = (entity_row(the_store, i) for i in ("person-a", "place-z", "item-m"))
    bravo_rows = [bravo, ("Bravo: x one", ("entity", "person-a")), ("Bravo: x two", ("entity", "person-a"))]
    place_rows = [place, ("alpha: x three", ("entity", "place-z"))]
    assert pairs(tab_lines(the_store, (), "all", hits)) == [
        h("People"), *bravo_rows, h("Places"), *place_rows, h("Items"), item,
        h("Quests"), ("Quest: x a", hook_ref("hook-c")), ("Quest: X b", hook_ref("hook-a")),
        ("Quest: x b", hook_ref("hook-b"))]
    assert pairs(tab_lines(the_store, (), "person", hits)) == [h("Non-player characters"), *bravo_rows]
    assert pairs(tab_lines(the_store, (), "place", hits)) == place_rows
    assert list(tab_lines(the_store, (), "session", hits)) == []
    assert tab_counts(the_store, (), hits) == (9, 3, 2, 0, 1, 0, 3, 0)


def test_searching_switches_to_all_once_then_keeps_the_tab_and_counts_only_the_matches(tmp_path):
    vm = loaded(write_ef(tmp_path))
    vm.set_tab(PEOPLE)
    vm.set_query("thorn")
    state = vm.state()
    assert state.tab == ALL
    assert list(state.entries) == ["People", "Lord Vael (person, NPC) — enemy", "Places", "Thornwick (place)"]

    vm.set_tab(PLACES)
    assert list(vm.state().entries) == ["Thornwick (place)"]
    vm.set_query("thornw")
    assert vm.state().tab == PLACES

    vm.set_query("vael")
    state = vm.state()
    assert state.tab == PLACES
    assert state.entries == ()
    assert state.entries_empty == NO_RESULTS_TAB
    assert state.tabs == ("All (1)", "People (1)", "Places (0)", "Factions (0)", "Items (0)", "Plot threads (0)",
                          "Quests (0)", "Sessions (0)")
    assert state.tab_dimmed == (False, False, True, True, True, True, True, True)

    vm.set_query("")
    state = vm.state()
    assert state.tab == PLACES
    assert list(state.entries) == ["Thornwick"]
    assert state.entries_empty == ""

    vm.set_query("mill key")
    state = vm.state()
    assert state.tab == ALL
    assert state.entries_empty == NO_RESULTS
    assert state.tabs[ALL] == "All (0)"
    assert state.tab_dimmed == (False, True, True, True, True, True, True, True)
    vm.set_tab(PLACES)
    assert vm.state().entries_empty == NO_RESULTS


def test_an_empty_category_with_no_query_says_so(tmp_path):
    vm = loaded(write_bf(tmp_path))
    vm.set_tab(ITEMS)
    state = vm.state()
    assert state.entries == ()
    assert state.entries_empty == TAB_EMPTY


@pytest.mark.parametrize("bad", [-1, 8, True, "1"])
def test_a_tab_that_is_not_a_listed_tab_number_is_refused_and_leaves_the_screen_as_it_was(tmp_path, bad):
    vm = loaded(write_ef(tmp_path))
    vm.set_tab(PEOPLE)
    state = vm.state()
    with pytest.raises(ValueError):
        vm.set_tab(bad)
    assert vm.state() == state


def test_choosing_a_tab_while_a_message_is_shown_is_refused():
    vm = new_vm()
    state = vm.state()
    with pytest.raises(ValueError):
        vm.set_tab(0)
    assert vm.state() == state
