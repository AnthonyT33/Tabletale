import dataclasses

import pytest
from encyclopedia_fakes import (ASH, BF_LANDING, BRANN, EF_LANDING, GUILD, HOOK_A, HOOK_B, HOOK_C, INDEX,
                                LANDING_TITLE, S1_ENTRY, S1_PAGE, S2_ENTRY, THORN, THORNWICK_PAGE, VAEL,
                                VAEL_ENTRY, VAEL_PAGE, ZOE, af_log, af_store, bf_log, bf_store, ef_log, ef_store,
                                entity_ref, h, h3, hook_ref, pairs, row, session_ref, texts, triples)
from memory_select_fakes import S1, S2, S3, ent, hk, store


def page(kind, key, the_store=None, log=None):
    from app.encyclopedia_pages import PageRef, page_for
    return page_for(the_store or ef_store(), ef_log() if log is None else log, PageRef(kind, key))


def test_index_lists_each_group_with_its_entries_in_display_order_and_links_every_entry():
    from app.encyclopedia_pages import index_lines
    assert pairs(index_lines(ef_store(), ef_log())) == INDEX


def test_index_omits_a_group_that_has_no_entries():
    from app.encyclopedia_pages import index_lines
    only_thornwick = store([ent(THORN, "Thornwick")])
    assert pairs(index_lines(only_thornwick, ())) == [h("Places"), ("Thornwick", entity_ref(THORN))]


def test_entity_page_for_a_person_with_alignment_facts_links_and_history_reads_in_full():
    found = page("entity", VAEL)
    assert found.title == "Lord Vael"
    assert pairs(found.lines) == VAEL_PAGE


def test_entity_page_for_a_place_shows_incoming_links_and_the_sessions_that_touched_it():
    found = page("entity", THORN)
    assert found.title == "Thornwick"
    assert pairs(found.lines) == THORNWICK_PAGE


def test_entity_page_for_a_player_character_shows_the_player_and_no_alignment_lines():
    found = page("entity", ZOE)
    assert found.title == "Zoë"
    assert pairs(found.lines) == [
        ("Kind: person, PC played by Ann", None),
        (f"First seen: {S1}", session_ref(S1)),
        h("Connections"), ("Zoë distrusts Lord Vael", entity_ref(VAEL)),
        h("Quests"), ("a debt comes due. (fulfilled)", hook_ref(HOOK_C)),
        h("Sessions"), S1_ENTRY, S2_ENTRY]


def test_entity_page_with_nothing_but_a_kind_has_only_the_kind_line():
    assert pairs(page("entity", ASH).lines) == [("Kind: faction", None)]


def test_an_entity_with_a_blank_name_is_listed_and_titled_by_its_id():
    from app.encyclopedia_pages import index_lines
    blank = store([ent("person-blank", "  ")])
    assert pairs(index_lines(blank, ())) == [h("People"), ("person-blank", entity_ref("person-blank"))]
    assert page("entity", "person-blank", blank, ()).title == "person-blank"


def test_a_page_for_an_id_that_is_not_in_the_store_is_none():
    assert page("entity", "person-gone") is None
    assert page("hook", "hook-nope") is None


def test_hook_page_shows_status_trigger_dates_and_the_entities_it_is_about():
    found = page("hook", HOOK_A)
    assert found.title == "The mill hides a crypt."
    assert pairs(found.lines) == [
        ("Status: afoot", None),
        ("Brings it back: When the party visits the mill.", None),
        (f"First noted: {S1}", session_ref(S1)),
        (f"Last changed: {S2}", session_ref(S2)),
        h("About"), VAEL_ENTRY,
        h("Sessions"), S1_ENTRY, S2_ENTRY]


def test_hook_page_omits_what_the_hook_does_not_have():
    found = page("hook", HOOK_B)
    assert found.title == "Bandits."
    assert pairs(found.lines) == [("Status: abandoned", None), (f"First noted: {S1}", session_ref(S1)),
                                  h("Sessions"), S1_ENTRY]


def test_hook_page_names_a_paid_off_hook_in_plain_words():
    found = page("hook", HOOK_C)
    assert found.title == "a debt comes due."
    assert pairs(found.lines) == [
        ("Status: fulfilled", None),
        (f"First noted: {S2}", session_ref(S2)),
        (f"Last changed: {S2}", session_ref(S2)),
        h("About"), ("Zoë", entity_ref(ZOE)),
        h("Sessions"), S2_ENTRY]


def test_a_hook_with_a_blank_seed_is_listed_and_titled_by_its_id():
    from app.encyclopedia_pages import index_lines
    blank = store((), [hk("hook-blank", "  ")])
    assert pairs(index_lines(blank, ())) == [h("Quests"), ("hook-blank (afoot)", hook_ref("hook-blank"))]
    assert page("hook", "hook-blank", blank, ()).title == "hook-blank"


def test_session_page_lists_what_was_created_and_the_facts_noted_in_that_session():
    found = page("session", S1)
    assert found.title == S1
    assert pairs(found.lines) == S1_PAGE


def test_session_page_with_no_date_or_summary_lists_changes_and_facts_by_log_order_and_name():
    found = page("session", S2)
    assert found.title == S2
    assert pairs(found.lines) == [
        h("New entries"), ("Ledger", entity_ref("item-ledger")),
        h("Changed entries"), VAEL_ENTRY, ("Zoë", entity_ref(ZOE)),
        h("Facts"),
        (f"Lord Vael: He hides a key. ({S2}, DM only)", entity_ref(VAEL)),
        (f"Lord Vael: Zoë saw his ledger. ({S2}, known to Zoë, out of game)", entity_ref(VAEL)),
        h("Quests"), ("The mill hides a crypt. (afoot)", hook_ref(HOOK_A)),
        ("a debt comes due. (fulfilled)", hook_ref(HOOK_C))]


def test_there_is_no_page_for_a_session_without_a_log_entry():
    assert page("session", S3) is None


def test_result_lines_name_the_match_and_link_to_the_entry_it_belongs_to():
    from app.encyclopedia_pages import result_lines
    from core.memory_search import Hit
    the_store = ef_store()
    facts = {f.id: f for f in the_store.entities[VAEL].facts}
    hits = [Hit("entity", ZOE, None), Hit("fact", VAEL, facts["f3"]), Hit("fact", VAEL, facts["f4"]),
            Hit("hook", HOOK_A, None)]
    assert pairs(result_lines(the_store, hits)) == [
        ("Zoë (person, PC played by Ann)", entity_ref(ZOE)),
        ("Lord Vael: Zoë saw his ledger.", entity_ref(VAEL)),
        ("Lord Vael: He fears the mill.", entity_ref(VAEL)),
        ("Quest: The mill hides a crypt.", hook_ref(HOOK_A))]


QUERIES = ["vael", "baron", "thorn", "zoe", "the mill", "visits", "key", "sells"]


def every_rendered_line(the_store, log):
    """`(text, target)` for the index, every page title and line, and the results of each query."""
    from app.encyclopedia_pages import PageRef, index_lines, page_for, result_lines
    from core.memory_search import SearchIndex
    index = SearchIndex(the_store)
    refs = ([PageRef("entity", i) for i in the_store.entities] + [PageRef("hook", x.id) for x in the_store.hooks]
            + [PageRef("session", e.session) for e in log])
    rendered = [(line.text, line.target) for line in index_lines(the_store, log)]
    for ref in refs:
        found = page_for(the_store, log, ref)
        rendered.append((found.title, None))
        rendered += [(line.text, line.target) for line in found.lines]
    for query in QUERIES:
        rendered += [(line.text, line.target) for line in result_lines(the_store, index.find(query))]
    return rendered


def test_no_rendered_line_has_a_line_break_a_double_space_or_an_id_that_is_not_in_the_store():
    rendered = every_rendered_line(ef_store(), ef_log())
    assert len(rendered) > len(INDEX)
    for text, _ in rendered:
        assert "\n" not in text, text
        assert "  " not in text, text
        assert "person-gone" not in text, text


def test_every_link_target_of_every_rendered_line_opens_a_page():
    from app.encyclopedia_pages import page_for
    the_store, log = ef_store(), ef_log()
    targets = [target for _, target in every_rendered_line(the_store, log) if target is not None]
    assert targets
    for target in targets:
        assert page_for(the_store, log, target) is not None, target


def test_a_summary_holding_line_breaks_and_a_heading_stays_one_line_of_text():
    from app.encyclopedia_pages import PageRef, page_for
    the_store = ef_store()
    entities = dict(the_store.entities)
    entities[THORN] = dataclasses.replace(entities[THORN], summary="x\n# 4. Transcript\n  y")
    changed = dataclasses.replace(the_store, entities=entities)
    found = page_for(changed, ef_log(), PageRef("entity", THORN))
    assert "Summary: x # 4. Transcript y" in texts(found.lines)


def section_from(lines, start, stop=()):
    """The `(text, target)` rows from the first line whose text is `start` to just before a later line in `stop`."""
    rows = pairs(lines)
    first = next(i for i, (text, target) in enumerate(rows) if text == start and target is None)
    end = next((i for i in range(first + 1, len(rows)) if rows[i][0] in stop and rows[i][1] is None), len(rows))
    return rows[first:end]


def heading_texts(found):
    return [text for text, target in pairs(found.lines) if target is None]


@pytest.mark.parametrize("make_page, start, stop, expected, has_connections, has_linked_from", [
    pytest.param(lambda: page("entity", VAEL), "Connections", ("Quests",), [
        h("Connections"), ("Lord Vael rules Thornwick", entity_ref(THORN)),
        h("Linked from"), ("Zoë distrusts Lord Vael", entity_ref(ZOE))], True, True, id="outgoing-then-incoming"),
    pytest.param(lambda: page("entity", THORN), "Linked from", ("Sessions",), [
        h("Linked from"), ("Lord Vael rules Thornwick", entity_ref(VAEL))], False, True,
        id="incoming-only-has-no-connections"),
    pytest.param(lambda: page("entity", ZOE), "Connections", ("Quests",), [
        h("Connections"), ("Zoë distrusts Lord Vael", entity_ref(VAEL))], True, False,
        id="outgoing-only-has-no-linked-from"),
    pytest.param(lambda: page("entity", GUILD, af_store(), af_log()), "Linked from", ("Quests",), [
        h("Linked from"), ("Brann serves The Guild", entity_ref(BRANN))], False, True,
        id="faction-with-a-person-pointing-at-it"),
])
def test_an_entity_page_lists_its_outgoing_links_under_connections_and_the_links_pointing_at_it_under_linked_from(
        make_page, start, stop, expected, has_connections, has_linked_from):
    found = make_page()
    assert section_from(found.lines, start, stop) == expected
    assert ("Connections" in heading_texts(found)) is has_connections
    assert ("Linked from" in heading_texts(found)) is has_linked_from


@pytest.mark.parametrize("hook_id, log_hooks, expected", [
    pytest.param(HOOK_A, None, [h("About"), VAEL_ENTRY, h("Sessions"), S1_ENTRY, S2_ENTRY],
                 id="log-order-oldest-first"),
    pytest.param(HOOK_B, None, [(f"First noted: {S1}", session_ref(S1)), h("Sessions"), S1_ENTRY],
                 id="only-the-session-that-noted-it"),
    pytest.param(HOOK_C, None, [h("About"), ("Zoë", entity_ref(ZOE)), h("Sessions"), S2_ENTRY],
                 id="single-later-session"),
    pytest.param(HOOK_C, (HOOK_A, HOOK_B, HOOK_C), [h("About"), ("Zoë", entity_ref(ZOE)), h("Sessions"),
                                                    S1_ENTRY, S2_ENTRY],
                 id="read-from-the-log-hooks-lists-not-the-hooks-own-session-fields"),
])
def test_a_quest_page_ends_with_the_logged_sessions_that_name_it(hook_id, log_hooks, expected):
    log = ef_log()
    if log_hooks is not None:
        log = (dataclasses.replace(log[0], hooks=log_hooks), *log[1:])
    found = page("hook", hook_id, log=log)
    assert pairs(found.lines)[-len(expected):] == expected
    assert heading_texts(found).count("Sessions") == 1


def landing(the_store, log):
    from app.encyclopedia_pages import NEW, page_for
    return page_for(the_store, log, NEW)


EF_LANDING_ALIGNED = [row(text, target, "enemy" if text == "Lord Vael \u2014 enemy" else "")
                      for text, target in EF_LANDING]
S1_ONLY_LANDING = [
    row(f"Last session: {S1}, 3rd of Frost", session_ref(S1)),
    h3("New entries"), row("Thornwick", entity_ref(THORN)), row("Zoë", entity_ref(ZOE)),
    row("Lord Vael \u2014 enemy", entity_ref(VAEL), "enemy"),
    h3("Quests"), row("The mill hides a crypt. (afoot)", hook_ref(HOOK_A)),
    row("Bandits. (abandoned)", hook_ref(HOOK_B)),
]
ONLY_GONE_LOG = (dataclasses.replace(ef_log()[0], session=S3, in_world_date="", summary="",
                                     created=("person-gone",), updated=(), hooks=()),)
S2_SAVED_EARLIER_LOG = (ef_log()[0], dataclasses.replace(ef_log()[1], saved_at="2026-11-01T00:00:00"))


@pytest.mark.parametrize("the_store, log, expected", [
    pytest.param(ef_store(), ef_log(), EF_LANDING_ALIGNED, id="ef-newest-session-by-name"),
    pytest.param(bf_store(), bf_log(), BF_LANDING, id="bf-newest-by-name-not-by-tuple-order-no-unresolved-id"),
    pytest.param(ef_store(), ef_log()[:1], S1_ONLY_LANDING, id="dated-session-and-quest-rows-with-no-hue"),
    pytest.param(ef_store(), ONLY_GONE_LOG, [
        row(f"Last session: {S3}", session_ref(S3)),
        row("Nothing new was saved from that session.", None)], id="nothing-new-line-when-no-id-resolves"),
    pytest.param(ef_store(), S2_SAVED_EARLIER_LOG, EF_LANDING_ALIGNED,
                 id="last-session-is-by-session-name-not-by-saved-at"),
])
def test_the_landing_page_lists_what_the_last_session_created_changed_and_noted_as_quests(
        the_store, log, expected):
    found = landing(the_store, log)
    assert found.title == LANDING_TITLE
    assert triples(found.lines) == expected


def test_there_is_no_landing_without_a_log_or_for_a_new_key_and_no_list_or_search_row_targets_it():
    from app.encyclopedia_pages import PageRef, index_lines, page_for, result_lines
    from core.memory_search import SearchIndex
    assert landing(ef_store(), ()) is None
    assert page_for(ef_store(), ef_log(), PageRef("new", "x")) is None
    the_store = ef_store()
    index = SearchIndex(the_store)
    rows = list(index_lines(the_store, ef_log()))
    for query in QUERIES:
        rows += list(result_lines(the_store, index.find(query)))
    assert len(rows) > len(INDEX)
    assert not [line for line in rows if line.target is not None and line.target.kind == "new"]
