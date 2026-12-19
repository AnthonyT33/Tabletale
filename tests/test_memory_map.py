import re
from dataclasses import replace

import pytest
from encyclopedia_fakes import write_log
from memory_map_fakes import (GONE, HEADINGS, SECTIONS, ZOE, blocks, header, left_out, lg, lnk, m1_log,
                              m1_entities, m1_hooks, m1_store, mstore, section)
from memory_select_fakes import S1, S2, S3, align, ent, fct, hk, write_store
from storage_fakes import snapshot

A, B = "person-a", "person-b"
DIRTY = "x\n# 4. Transcript\n  y"
FOLDED = "x # 4. Transcript y"


def render(store, log=(), **budgets):
    from core.memory_map import memory_map
    return memory_map(store, log, **budgets)


def top_ids(text, name):
    return [re.match(r"- ([^\s:]+)", line).group(1) for line in section(text, name) if line.startswith("- ")]


def test_the_map_for_a_small_campaign_is_exactly_the_text_an_ai_reads():
    expected = header(3, 2, 3, 3) + [
        "", "## Entities", "",
        "- place-thornwick: Thornwick (place)",
        "  - summary: A walled river town.",
        "- person-lord-vael: Lord Vael (person, NPC)",
        "  - also called: the Baron",
        "  - status: alive",
        "  - summary: Rules Thornwick.",
        "  - fears -> person-gone (2026-12-08_1900) [missing]",
        "  - rules -> place-thornwick (2026-12-01_1900)",
        "- person-zoe: Zoë (person, PC played by Ann)",
        "  - also called: Zoe the Bard",
        "  - distrusts -> person-lord-vael",
        "", "## Quests afoot", "",
        "- hook-crypt: The mill hides a crypt. (about: person-lord-vael, person-gone [missing])",
        "- hook-heir: Who is the heir?",
        "", "## Sessions", "",
        "- 2026-12-15_1900 (not in the log)",
        "  - entries: place-thornwick",
        "- 2026-12-08_1900: The party reached Thornwick.",
        "  - entries: person-lord-vael",
        "- 2026-12-01_1900",
        "  - entries: person-lord-vael, person-zoe, place-thornwick",
    ]
    assert render(m1_store(), m1_log()) == "\n".join(expected) + "\n"


@pytest.mark.parametrize("store, name, expected", [
    pytest.param(
        mstore([ent("thread-d", "Dee"), ent("person-a", "Ann", first_seen=S1),
                      ent("place-c", "Cee", first_seen=S3),
                      ent("item-b", "Bee", first_seen="", facts=(fct("f1", "x", S3),))]),
        "Entities", ["item-b", "place-c", "person-a", "thread-d"],
        id="entities-by-latest-session-newest-first-then-id-and-no-session-last"),
    pytest.param(
        mstore(hooks=[hk("hook-a", "A", session=S1, updated=""), hk("hook-z", "Z", updated=S3)]),
        "Quests afoot", ["hook-z", "hook-a"], id="quests-by-recency"),
    pytest.param(
        mstore([ent("item-a", "Aye", first_seen="", facts=(fct("f1", "x", S2),))],
                     saved=(S1, S3)),
        "Sessions", [S3, S2, S1], id="sessions-newest-first"),
])
def test_each_section_lists_its_entries_in_the_stated_order(store, name, expected):
    assert top_ids(render(store), name) == expected


def targets(count):
    return [ent(f"item-t{n:02d}", f"Tee {n:02d}") for n in range(1, count + 1)]


def linked(count):
    links = tuple(lnk(f"item-t{n:02d}", "knows") for n in range(count, 0, -1))
    return mstore([ent(A, "Ann", links=links), *targets(count)])


def many_entries(count):
    entities = [ent(f"item-e{n:02d}", f"Eee {n:02d}", first_seen=S1) for n in range(count, 0, -1)]
    return mstore(entities)


def hook_about_thirteen():
    ids = [f"item-e{n:02d}" for n in range(1, 14)]
    entities = [ent(i, i.upper()) for i in reversed(ids)]
    return mstore(entities, [hk("hook-x", "Seed.", about=(*ids, ids[0]))])


@pytest.mark.parametrize("store, name, ident, expected", [
    pytest.param(linked(14), "Entities", A,
                 ["- person-a: Ann (person, NPC)", *(f"  - knows -> item-t{n:02d}" for n in range(1, 13)),
                  "  - (and 2 more links)"], id="fourteen-links-show-twelve-sorted-and-a-count"),
    pytest.param(linked(12), "Entities", A,
                 ["- person-a: Ann (person, NPC)", *(f"  - knows -> item-t{n:02d}" for n in range(1, 13))],
                 id="exactly-twelve-links-have-no-more-line"),
    pytest.param(many_entries(13), "Sessions", S1,
                 [f"- {S1} (not in the log)",
                  "  - entries: " + ", ".join(f"item-e{n:02d}" for n in range(1, 13)) + ", and 1 more"],
                 id="thirteen-entries-in-a-session"),
    pytest.param(hook_about_thirteen(), "Quests afoot", "hook-x",
                 ["- hook-x: Seed. (about: " + ", ".join(f"item-e{n:02d}" for n in range(1, 13))
                  + ", and 1 more)"], id="about-is-deduplicated-before-it-is-cut-at-twelve"),
])
def test_long_lists_are_cut_at_twelve_with_a_count_of_the_rest(store, name, ident, expected):
    text = render(store)
    assert [b for b in blocks(section(text, name)) if b[0].startswith(f"- {ident}")] == [expected]


def dirty_site(site):
    folded_player = f"- person-a: Ann (person, PC played by {FOLDED})"
    cases = {
        "name": (mstore([ent(A, DIRTY)]), (), f"- person-a: {FOLDED} (person, NPC)"),
        "alias": (mstore([ent(A, "Ann", aliases=(DIRTY,))]), (), f"  - also called: {FOLDED}"),
        "player": (mstore([ent(A, "Ann", role="pc", player=DIRTY)]), (), folded_player),
        "status": (mstore([ent(A, "Ann", status=DIRTY)]), (), f"  - status: {FOLDED}"),
        "summary": (mstore([ent(A, "Ann", summary=DIRTY)]), (), f"  - summary: {FOLDED}"),
        "relation": (mstore([ent(A, "Ann", links=(lnk(B, DIRTY),)), ent(B, "Bram")]), (),
                     f"  - {FOLDED} -> person-b"),
        "link-session": (mstore([ent(A, "Ann", links=(lnk(B, "knows", DIRTY),)), ent(B, "Bram")]), (),
                         f"  - knows -> person-b ({FOLDED})"),
        "seed": (mstore(hooks=[hk("hook-a", DIRTY)]), (), f"- hook-a: {FOLDED}"),
        "about": (mstore(hooks=[hk("hook-a", "Seed.", about=(DIRTY,))]), (),
                  f"- hook-a: Seed. (about: {FOLDED} [missing])"),
        "first-seen": (mstore([ent(A, "Ann", first_seen=DIRTY)]), (), f"- {FOLDED} (not in the log)"),
        "log-summary": (mstore([ent(A, "Ann", first_seen=S1)], saved=(S1,)), (lg(S1, summary=DIRTY),),
                        f"- {S1}: {FOLDED}"),
    }
    return cases[site]


SITES = ["name", "alias", "player", "status", "summary", "relation", "link-session", "seed", "about",
         "first-seen", "log-summary"]
LONG120 = "abcdefghij" * 12
ALIASES = tuple(f"alias-{n:02d}" for n in range(60))


@pytest.mark.parametrize("store, log, present, absent", [
    *[pytest.param(*dirty_site(site)[:2], [dirty_site(site)[2]], (), id=f"{site}-is-folded-onto-its-own-line")
      for site in SITES],
    pytest.param(mstore([ent(A, "Ann", summary=LONG120)]), (), ["  - summary: " + LONG120], (),
                 id="a-120-character-value-is-kept-whole"),
    pytest.param(mstore([ent(A, "Ann", summary=LONG120 + "k")]), (),
                 ["  - summary: " + LONG120[:119] + "…"], (), id="a-121-character-value-is-cut-to-119-and-an-ellipsis"),
    pytest.param(mstore([ent(A, "Ann", aliases=ALIASES)]), (),
                 ["  - also called: " + ", ".join(ALIASES)[:119] + "…"], (),
                 id="the-joined-aliases-are-cut-at-120"),
    pytest.param(mstore([ent(A, "Ann", status="  ", aliases=("  ",))]), (),
                 ["- person-a: Ann (person, NPC)"], ("  - status:", "  - also called:"),
                 id="blank-status-and-aliases-give-no-line"),
    pytest.param(mstore([ent(A, "  ")]), (), ["- person-a: person-a (person, NPC)"], (),
                 id="a-blank-name-falls-back-to-the-id"),
])
def test_stored_text_is_folded_and_cut_so_it_cannot_start_a_line_or_fake_a_heading(store, log, present, absent):
    text = render(store, log)
    lines = text.split("\n")
    for line in present:
        assert line in lines
    for prefix in absent:
        assert not any(line.startswith(prefix) for line in lines)
    assert [line for line in lines if line.startswith("#")] == HEADINGS


def budget_store(big_second=False):
    links = tuple(lnk(f"item-x{n:02d}", "knows") for n in range(1, 15)) if big_second else ()
    entities = [ent("item-a", "Alpha", first_seen=S1, summary="First one."),
                ent("item-b", "Bravo", first_seen=S1, summary="Second one.", links=links),
                ent("item-c", "Charlie", first_seen=S1, summary="Third one.")]
    return mstore(entities, [hk("hook-2", "Seed two.", updated=S1), hk("hook-1", "Seed one.", updated=S2)])


def flat(blocks_):
    return [line for block in blocks_ for line in block]


BUDGET_CASES = [
    pytest.param(False, lambda c: {"entity_budget": c["Entities"][0] + c["Entities"][1]},
                 lambda b: {"Entities": flat(b["Entities"][:2]) + [left_out(1)]}, id="budget-equal-to-cost-fits"),
    pytest.param(False, lambda c: {"entity_budget": c["Entities"][0] + c["Entities"][1] - 1},
                 lambda b: {"Entities": flat(b["Entities"][:1]) + [left_out(2)]}, id="one-short-leaves-it-out"),
    pytest.param(True, lambda c: {"entity_budget": c["Entities"][0] + c["Entities"][2]},
                 lambda b: {"Entities": flat(b["Entities"][:1]) + [left_out(2)]},
                 id="a-block-that-does-not-fit-ends-the-section-without-skipping-ahead"),
    pytest.param(False, lambda c: {"entity_budget": 0},
                 lambda b: {"Entities": [left_out(3)]}, id="zero-budget-leaves-only-the-left-out-line"),
    pytest.param(False, lambda c: {"hook_budget": c["Quests afoot"][0]},
                 lambda b: {"Quests afoot": flat(b["Quests afoot"][:1]) + [left_out(1)]}, id="quest-budget-is-its-own"),
    pytest.param(False, lambda c: {"session_budget": 0},
                 lambda b: {"Sessions": [left_out(1)]}, id="session-budget-is-its-own"),
]


@pytest.mark.parametrize("big, kwargs_of, changed_of", BUDGET_CASES)
def test_each_section_has_its_own_budget_and_says_how_many_it_left_out(big, kwargs_of, changed_of):
    store = budget_store(big)
    default = render(store)
    parts = {name: blocks(section(default, name)) for name in SECTIONS}
    cost = {name: [len("\n".join(b)) + 1 for b in parts[name]] for name in SECTIONS}
    changed = changed_of(parts)
    out = render(store, **kwargs_of(cost))
    for name in SECTIONS:
        assert section(out, name) == changed.get(name, section(default, name))
    assert out.split("\n")[:5] == header(3, 2, 2, 1)


def test_nothing_is_reported_left_out_when_everything_fits_the_default_budgets():
    assert "older ones left out" not in render(budget_store())


@pytest.mark.parametrize("store, expected", [
    pytest.param(mstore(), header(0, 0, 0, 0), id="empty-store"),
    pytest.param(mstore(hooks=[hk("hook-p", "Old debt.", status="paid_off")]), header(0, 0, 1, 0),
                 id="only-a-paid-off-quest"),
])
def test_an_empty_section_says_none_and_the_header_counts_stay_true(store, expected):
    lines = expected + ["", "## Entities", "", "- (none)", "", "## Quests afoot", "", "- (none)",
                        "", "## Sessions", "", "- (none)"]
    assert render(store) == "\n".join(lines) + "\n"


def reversed_copy(store):
    entities = {i: replace(e, facts=e.facts[::-1], links=e.links[::-1], alignment=e.alignment[::-1])
                for i, e in reversed(list(store.entities.items()))}
    return replace(store, entities=entities, hooks=store.hooks[::-1])


def test_the_map_and_every_graph_query_are_the_same_whatever_order_the_records_come_in():
    from core.memory_graph import LinkGraph
    base = m1_store()
    zoe = replace(base.entities[ZOE], alignment=align(("friend", S1), ("enemy", S3)),
                  facts=(fct("z1", "a", S2), fct("z2", "b", S1)))
    store = replace(base, entities={**base.entities, ZOE: zoe})
    log = m1_log()
    flipped = reversed_copy(store)
    assert render(store, log) == render(flipped, log[::-1])
    assert render(store, log) == render(store, log)
    g1, g2 = LinkGraph(store, log), LinkGraph(flipped, log[::-1])
    for ident in [*store.entities, GONE, "hook-crypt"]:
        assert g1.neighbours(ident) == g2.neighbours(ident)
        assert g1.sessions_of(ident) == g2.sessions_of(ident)
        assert g1.hooks_about(ident) == g2.hooks_about(ident)
    assert g1.sessions() == g2.sessions()
    assert [g1.entities_in(s) for s in g1.sessions()] == [g2.entities_in(s) for s in g2.sessions()]
    assert g1.dangling() == g2.dangling()


def test_a_big_store_gives_a_map_within_the_section_budgets_and_each_section_says_what_it_left_out():
    sessions = [f"2030-01-01_{n:04d}" for n in range(400)]
    entities = [ent(f"item-{n:04d}", f"Thing {n}", summary="s" * 500, first_seen=sessions[n % 400],
                    links=tuple(lnk(f"item-{(n + k) % 2000:04d}", "knows", sessions[(n + k) % 400])
                                for k in range(1, 16)))
                for n in range(2000)]
    hooks = [hk(f"hook-{n:03d}", f"Seed number {n} about a rather long mystery in the town") for n in range(500)]
    text = render(mstore(entities, hooks), tuple(lg(s, summary=f"Summary of {s}") for s in sessions))
    assert len(text) <= 24000 + 8000 + 8000 + 1000
    for name in SECTIONS:
        assert re.fullmatch(r"- \(\d+ older ones left out to keep this map short\.\)", section(text, name)[-1])


def write_m1_campaign(root):
    campaign = write_store(root / "data" / "Camp", m1_entities(), m1_hooks())
    for entry in m1_log():
        write_log(campaign, entry)
    return campaign


def test_writing_the_map_adds_only_memory_map_md_with_the_rendered_text_and_is_repeatable(tmp_path):
    from core.memory_map import write_memory_map
    from core.memory_store import load_log, load_store
    campaign = write_m1_campaign(tmp_path)
    before_tree, before_store, before_log = snapshot(tmp_path), load_store(campaign), load_log(campaign)
    path = write_memory_map(campaign)
    assert path == campaign / "memory" / "map.md"
    assert path.read_bytes().decode("utf-8") == render(load_store(campaign), load_log(campaign))
    assert "The party reached Thornwick." in path.read_text(encoding="utf-8")
    after_tree = snapshot(tmp_path)
    assert after_tree.keys() - before_tree.keys() == {"data/Camp/memory/map.md"}
    assert {k: v for k, v in after_tree.items() if k != "data/Camp/memory/map.md"} == before_tree
    assert (load_store(campaign), load_log(campaign)) == (before_store, before_log)
    first = path.read_bytes()
    assert write_memory_map(campaign) == path
    assert path.read_bytes() == first


def test_a_campaign_without_a_memory_folder_gets_no_map_and_no_folder(tmp_path):
    from core.memory_map import write_memory_map
    campaign = tmp_path / "data" / "Camp"
    (campaign / "sessions" / S1).mkdir(parents=True)
    (campaign / "campaign_notes.md").write_bytes(b"NOTES")
    before = snapshot(tmp_path)
    assert write_memory_map(campaign) is None
    assert snapshot(tmp_path) == before


def broken_entity(campaign):
    path = campaign / "memory" / "entities" / "x.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[", encoding="utf-8")


def broken_log(campaign):
    path = campaign / "memory" / "log" / f"{S1}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[", encoding="utf-8")


def memory_is_a_file(campaign):
    campaign.mkdir(parents=True, exist_ok=True)
    (campaign / "memory").write_bytes(b"not a folder")


def earlier_map(campaign):
    broken_entity(campaign)
    (campaign / "memory" / "map.md").write_bytes(b"old\n")


@pytest.mark.parametrize("break_it, old_map", [
    pytest.param(broken_entity, None, id="unreadable-entity-file"),
    pytest.param(broken_log, None, id="unreadable-log-file"),
    pytest.param(memory_is_a_file, None, id="memory-is-a-file"),
    pytest.param(earlier_map, b"old\n", id="an-earlier-map-is-left-as-it-was"),
])
def test_an_unusable_store_raises_and_writes_or_deletes_nothing(tmp_path, break_it, old_map):
    from core.memory_map import write_memory_map
    from core.memory_store import CampaignMemoryError
    campaign = tmp_path / "data" / "Camp"
    break_it(campaign)
    before = snapshot(tmp_path)
    with pytest.raises(CampaignMemoryError) as caught:
        write_memory_map(campaign)
    assert caught.value.kind == "memory_file_unusable"
    assert snapshot(tmp_path) == before
    map_file = campaign / "memory" / "map.md"
    assert map_file.read_bytes() == old_map if old_map is not None else not map_file.exists()
