import pytest
from encyclopedia_fakes import (AF_BRANN, AF_CATO, AF_GUILD, AF_GUILD_PAGE, AF_HOOK_ENTRY, AF_INDEX,
                                AF_S1_ENTRY, AF_S2_ENTRY, AF_WARD, BRANN, CATO, GUILD, HOOK_X, VAEL, VAEL_PAGE,
                                WARD, af_log, af_store, ef_log, ef_store, entity_ref, h3, hook_ref, row,
                                session_ref, triples)
from memory_select_fakes import S1, S2

from core.memory_store import ALIGNMENTS, current_alignment


def page(kind, key, the_store=None, log=None):
    from app.encyclopedia_pages import PageRef, page_for
    return page_for(the_store or af_store(), af_log() if log is None else log, PageRef(kind, key))


def results(the_store, log, query):
    from app.encyclopedia_pages import result_lines
    from core.memory_search import SearchIndex
    return result_lines(the_store, SearchIndex(the_store).find(query))


def test_index_entries_carry_the_current_alignment_as_word_and_colour_and_the_word_comes_from_the_names():
    import app.messages
    from app.encyclopedia_pages import index_lines
    assert triples(index_lines(af_store(), af_log())) == AF_INDEX
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(app.messages.ALIGNMENT_NAMES, "ally", "ALLY")
        patch.setitem(app.messages.ALIGNMENT_NAMES, "neutral", "NEUTRAL")
        patch.setitem(app.messages.ALIGNMENT_NAMES, "enemy", "ENEMY")
        shown = {line.target.key: (line.text, line.alignment)
                 for line in index_lines(af_store(), af_log()) if line.target}
        guild_page = triples(page("entity", GUILD).lines)
    assert shown[BRANN] == ("Brann \u2014 ALLY", "ally")
    assert shown[GUILD] == ("The Guild \u2014 NEUTRAL", "neutral")
    assert shown[WARD] == ("Ward \u2014 ALLY", "ally")
    assert shown["person-dax"] == ("Dax \u2014 ally", "")
    assert ("Toward the party: NEUTRAL", None, "neutral") in guild_page
    assert (f"ENEMY since {S1}", session_ref(S1), "enemy") in guild_page
    assert (f"ALLY since {S2}", session_ref(S2), "ally") in guild_page


WARD_PAGE = [
    row("Kind: faction", None),
    row("Toward the party: ally", None, "ally"),
    h3("Toward the party over time"), row("ally", None, "ally"),
    h3("Sessions"), AF_S2_ENTRY,
]
BRANN_PAGE = [
    row("Kind: person, NPC", None),
    row(f"First seen: {S1}", session_ref(S1)),
    row("Toward the party: ally", None, "ally"),
    h3("Toward the party over time"), row(f"ally since {S1}", session_ref(S1), "ally"),
    h3("Facts"), row(f"Brann owes the Guild. ({S1}, party knows)", session_ref(S1)),
    h3("Connections"), row("Brann serves The Guild", entity_ref(GUILD)),
    h3("Quests"), AF_HOOK_ENTRY,
    h3("Sessions"), AF_S1_ENTRY,
]
VAEL_ALIGNED = {"Toward the party: enemy": "enemy", f"neutral since {S1}": "neutral",
                f"enemy since {S2}": "enemy"}
VAEL_ALIGNED_PAGE = [row(text, target, VAEL_ALIGNED.get(text, "")) for text, target in VAEL_PAGE]


@pytest.mark.parametrize("make_page, expected", [
    pytest.param(lambda: page("entity", GUILD), AF_GUILD_PAGE, id="guild-latest-by-session-not-by-file-order"),
    pytest.param(lambda: page("entity", WARD), WARD_PAGE, id="ward-history-line-with-a-blank-session"),
    pytest.param(lambda: page("entity", BRANN), BRANN_PAGE, id="brann-facts-and-connections-uncoloured"),
    pytest.param(lambda: page("entity", VAEL, ef_store(), ef_log()), VAEL_ALIGNED_PAGE, id="lord-vael"),
])
def test_an_entity_page_colours_the_now_line_and_each_history_line_by_its_own_value_and_nothing_else(
        make_page, expected):
    assert triples(make_page().lines) == expected


@pytest.mark.parametrize("query, expected", [
    pytest.param("guild", [row("The Guild (faction) — neutral", entity_ref(GUILD), "neutral"),
                           row("Brann: Brann owes the Guild.", entity_ref(BRANN)),
                           row("Quest: The Guild calls in a debt.", hook_ref(HOOK_X))], id="guild"),
    pytest.param("brann", [row("Brann (person, NPC) — ally", entity_ref(BRANN), "ally"),
                           row("Brann: Brann owes the Guild.", entity_ref(BRANN))], id="brann"),
    pytest.param("cato", [row("Cato (person, NPC)", entity_ref(CATO)),
                          row("Cato: Cato is totally loyal.", entity_ref(CATO))], id="cato-unaligned"),
])
def test_search_results_colour_an_entity_hit_and_leave_fact_and_hook_hits_plain(query, expected):
    assert triples(results(af_store(), af_log(), query)) == expected


@pytest.mark.parametrize("make_page, expected", [
    pytest.param(lambda: page("hook", HOOK_X), [
        row("Status: afoot", None), row(f"First noted: {S1}", session_ref(S1)),
        h3("About"), AF_GUILD, AF_CATO, AF_BRANN, h3("Sessions"), AF_S1_ENTRY], id="hook-about-entries"),
    pytest.param(lambda: page("session", S1), [
        row("Summary: Met the Guild.", None),
        h3("New entries"), AF_BRANN, AF_GUILD,
        h3("Changed entries"), AF_CATO,
        h3("Facts"),
        row(f"Brann: Brann owes the Guild. ({S1}, party knows)", entity_ref(BRANN)),
        row(f"Cato: Cato is totally loyal. ({S1}, party knows)", entity_ref(CATO)),
        h3("Quests"), AF_HOOK_ENTRY], id="session-new-and-changed-entries"),
    pytest.param(lambda: page("session", S2), [
        h3("New entries"), AF_WARD, h3("Changed entries"), AF_GUILD], id="session-with-no-summary"),
])
def test_hook_and_session_pages_colour_their_entity_entries_and_nothing_else(make_page, expected):
    assert triples(make_page().lines) == expected


QUERIES = ("guild", "brann", "cato", "vael", "thorn")
HEADING_KEYS = ("encyclopedia_facts", "encyclopedia_links", "encyclopedia_alignment_history",
                "encyclopedia_about", "encyclopedia_created", "encyclopedia_updated")
PLAIN_SECTIONS = ("encyclopedia_facts", "encyclopedia_links")


def every_line(the_store, log):
    """`(section, hit_kind, line)`: the index, each page and each search hit's result line."""
    from app.encyclopedia_pages import PageRef, index_lines, page_for, result_lines
    from app.messages import ENCYCLOPEDIA_GROUPS, MESSAGES
    from core.memory_search import SearchIndex
    headings = {MESSAGES[k] for k in HEADING_KEYS} | set(ENCYCLOPEDIA_GROUPS.values())
    plain = {MESSAGES[k] for k in PLAIN_SECTIONS} | {ENCYCLOPEDIA_GROUPS["hook"], ENCYCLOPEDIA_GROUPS["session"]}
    refs = ([PageRef("entity", i) for i in the_store.entities] + [PageRef("hook", x.id) for x in the_store.hooks]
            + [PageRef("session", e.session) for e in log])
    found = []
    for lines in [index_lines(the_store, log)] + [page_for(the_store, log, ref).lines for ref in refs]:
        section = ""
        for line in lines:
            is_heading = line.target is None and line.text in headings
            section = line.text if is_heading else section
            found.append(("heading" if is_heading else "plain" if section in plain else "", "", line))
    index = SearchIndex(the_store)
    for query in QUERIES:
        for hit in index.find(query):
            found.append(("", hit.kind, result_lines(the_store, [hit])[0]))
    return found


@pytest.mark.parametrize("make", [ef_store, af_store])
def test_every_coloured_line_names_its_word_and_matches_its_target_and_no_other_line_is_coloured(make):
    from app.messages import ALIGNMENT_NAMES
    from core.memory_select import tokens
    the_store = make()
    log = ef_log() if make is ef_store else af_log()
    lines = every_line(the_store, log)
    assert len(lines) > 40
    coloured = 0
    for section, hit_kind, line in lines:
        assert line.alignment in (*ALIGNMENTS, ""), line
        if section or hit_kind in ("fact", "hook"):
            assert line.alignment == "", (section, hit_kind, line)
        if not line.alignment:
            continue
        coloured += 1
        word, text = tokens(ALIGNMENT_NAMES[line.alignment]), tokens(line.text)
        assert any(text[i:i + len(word)] == word for i in range(len(text))), line
        if line.target and line.target.kind == "entity":
            assert line.alignment == current_alignment(the_store.entities[line.target.key]), line
    assert coloured >= 4
