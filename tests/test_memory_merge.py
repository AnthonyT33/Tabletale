"""What merging two entries does to the campaign memory, before anything is written."""
from dataclasses import replace

import pytest
from memory_map_fakes import lg, lnk
from memory_merge_fakes import (GRAK, MILL, MOON, MOON_TEXTS, RANDY, RANDY_TEXTS, fixture_store, log, references)
from memory_select_fakes import S1, S2, S3, S4, align, ent, fct, hk, store

KAY = "person-kay"
DEE = "person-dee"


def merge(memory_store, entries, keep, drop):
    from core.memory_merge import merged_store
    merged, merged_log = merged_store(memory_store, entries, keep, drop)
    return merged, tuple(merged_log)


def test_merging_moves_every_fact_to_the_kept_entry_and_keeps_the_other_name_as_an_alias():
    before = fixture_store()

    merged, _ = merge(before, log(), RANDY, MOON)

    kept = merged.entities[RANDY]
    assert [f.text for f in kept.facts] == [*RANDY_TEXTS, *MOON_TEXTS]
    assert [f.id for f in kept.facts] == [f"{S2}-f{n}" for n in range(1, 14)] + [f"{S1}-f{n}" for n in range(1, 7)]
    assert (kept.id, kept.kind, kept.name, kept.aliases) == (RANDY, "person", "Randy", ("Moonshade Man",))
    assert (kept.role, kept.player, kept.first_seen) == ("pc", "Nolan", S1)
    assert sorted(merged.entities) == sorted([RANDY, GRAK, MILL])
    assert before == fixture_store()


def person(entity_id, name, **fields):
    return ent(entity_id, name, **fields)


KEPT_CASES = [
    pytest.param(dict(name="Moonshade Man"), dict(name="Randy", role="pc", player="Nolan", voice="Nolan as Randy"),
                 dict(name="Moonshade Man", aliases=("Randy",), role="pc", player="Nolan", voice="Nolan as Randy"),
                 id="the-non-player-name-kept-still-a-player-character"),
    pytest.param(dict(player="Typo"), dict(role="pc", player="Nolan"), dict(role="pc", player="Nolan"),
                 id="the-player-character-s-player-beats-one-typed-on-a-non-player"),
    pytest.param(dict(role="pc", player="Nolan"), dict(role="pc", player="Ann"), dict(player="Nolan"),
                 id="two-players-the-kept-entry-s-stays"),
    pytest.param(dict(role="pc", player="  "), dict(player="Ann"), dict(role="pc", player="Ann"),
                 id="a-blank-player-is-filled"),
    pytest.param({}, {}, dict(role="npc", player=""), id="two-non-players-stay-non-player"),
    pytest.param(dict(voice="Kay voice"), dict(voice="Dee voice"), dict(voice="Kay voice"), id="kept-voice-stays"),
    pytest.param(dict(name="Randy", aliases=("Moon Man", "Zo\u00eb", "Stra\u00dfe")),
                 dict(name="moon   man", aliases=("RANDY", "Zoe\u0308", "STRASSE", "the stranger", "The  Stranger")),
                 dict(aliases=("Moon Man", "Zo\u00eb", "Stra\u00dfe", "the stranger")),
                 id="aliases-that-differ-only-in-case-spacing-or-form-are-not-repeated"),
    pytest.param(dict(summary="Rules the north."), dict(summary="Sells lanterns."),
                 dict(summary="Rules the north. Sells lanterns."), id="summaries-joined"),
    pytest.param(dict(summary="Rules the north."), dict(summary="  "), dict(summary="Rules the north."),
                 id="blank-summary-adds-nothing"),
    pytest.param(dict(summary="A tall man in a grey cloak."), dict(summary="in a  GREY cloak"),
                 dict(summary="A tall man in a grey cloak."), id="contained-summary-adds-nothing"),
    pytest.param(dict(status="dead"), dict(status="alive"), dict(status="dead"), id="kept-status-stays"),
    pytest.param(dict(status="  "), dict(status="alive"), dict(status="alive"), id="blank-status-takes-the-other"),
    pytest.param(dict(first_seen=S2), dict(first_seen="  "), dict(first_seen=S2), id="other-first-seen-blank"),
    pytest.param(dict(first_seen="  "), dict(first_seen=S2), dict(first_seen=S2), id="kept-first-seen-blank"),
    pytest.param(dict(first_seen=S1), dict(first_seen=S2), dict(first_seen=S1), id="kept-first-seen-earlier"),
    pytest.param(dict(alignment=align(("enemy", S3), ("ally", S2))),
                 dict(alignment=align(("neutral", S1), ("enemy", S2))),
                 dict(alignment=align(("neutral", S1), ("ally", S2), ("enemy", S3))),
                 id="one-alignment-per-session-in-order-kept-wins"),
]


@pytest.mark.parametrize("kept_fields, other_fields, expected", KEPT_CASES)
def test_each_field_of_the_kept_entry_follows_its_rule(kept_fields, other_fields, expected):
    kept = replace(person(KAY, "Kay"), **kept_fields)
    other = replace(person(DEE, "Dee"), **other_fields)

    merged, _ = merge(store([kept, other]), (), KAY, DEE)

    result = merged.entities[KAY]
    assert {field: getattr(result, field) for field in expected} == expected
    assert sorted(merged.entities) == [KAY]


def test_a_summary_the_kept_entry_lacks_is_not_lost():
    merged, _ = merge(store([person(KAY, "Kay"), person(DEE, "Dee", summary="Sells lanterns.")]), (), KAY, DEE)

    assert merged.entities[KAY].summary.strip() == "Sells lanterns."


def test_merging_two_places_gives_neither_a_role_nor_a_player():
    places = [ent("place-mill", "The Mill"), ent("place-old-mill", "Old Mill")]

    merged, _ = merge(store(places), (), "place-mill", "place-old-mill")

    result = merged.entities["place-mill"]
    assert (result.role, result.player, result.voice, result.aliases) == ("", "", "", ("Old Mill",))


def test_clashing_fact_ids_are_renumbered_and_only_a_fact_equal_in_everything_is_left_out():
    kept = person(KAY, "Kay", facts=(
        fct("a", "Kay lifted the gate.", S1),
        fct("b", "Kay has a dog.", S1, known_by="party"),
        fct("a-2", "Kay keeps a ring.", S1)))
    other = person(DEE, "Dee", facts=(
        fct("a-3", "Dee owns a mule.", S1),
        fct("a", "Dee sells lanterns.", S1),
        fct("other-id", "Kay has a dog.", S1, known_by="party"),
        fct("c", "Kay has a dog.", S2, known_by="party"),
        fct("d", "Kay lifted the gate.", S1, known_by="party")))

    merged, _ = merge(store([kept, other]), (), KAY, DEE)

    facts = merged.entities[KAY].facts
    assert [(f.id, f.text) for f in facts] == [
        ("a", "Kay lifted the gate."), ("b", "Kay has a dog."), ("a-2", "Kay keeps a ring."),
        ("a-3", "Dee owns a mule."), ("a-4", "Dee sells lanterns."), ("c", "Kay has a dog."),
        ("d", "Kay lifted the gate.")]


def test_every_reference_to_the_merged_away_entry_points_at_the_kept_one_once():
    kept = person(RANDY, "Randy",
                  links=(lnk(MOON, "distrusts", S1), lnk(MILL, "visits", S1), lnk(RANDY, "talks to", S1)),
                  facts=(fct("k1", "Kept note.", S1, known_by="characters", characters=(MOON,)),))
    other = person(MOON, "Moonshade Man",
                   links=(lnk(RANDY, "follows", S1), lnk(MILL, "VISITS", S2), lnk(GRAK, "owes", S2),
                          lnk(MOON, "hums to", S2)),
                   facts=(fct("m1", "Moved note.", S2, known_by="characters", characters=(MOON, RANDY)),))
    grak = person(GRAK, "Grak",
                  links=(lnk(RANDY, "fears", S1), lnk(MOON, "FEARS", S2), lnk(MOON, "HATES", S2),
                         lnk(RANDY, "hates", S1), lnk(MILL, "guards", S1)),
                  facts=(fct("g1", "Grak saw both.", S1, known_by="characters", characters=(RANDY, MOON)),))
    mill = ent(MILL, "The Mill",
               facts=(fct("p1", "A meeting.", S1, known_by="characters", characters=(MOON, GRAK)),))
    bystander = person("person-bystander", "Bea", links=(lnk(MILL, "owns", S1), lnk(MILL, "OWNS", S2),
                                                         lnk(RANDY, "likes", S1)),
                       facts=(fct("b1", "Bea saw Kay.", S1, known_by="characters", characters=(RANDY,)),))
    both = hk("hook-both", "Both.", about=(RANDY, MOON, GRAK))
    last = hk("hook-last", "Last.", about=(GRAK, MOON))
    apart = hk("hook-apart", "Apart.", about=(GRAK,), trigger="Later.")

    merged, _ = merge(store([kept, other, grak, mill, bystander], [both, last, apart]), (), RANDY, MOON)

    assert MOON not in references(merged)
    result = merged.entities[RANDY]
    assert sorted((link.to, link.relation) for link in result.links) == [(GRAK, "owes"), (MILL, "visits")]
    assert [f.characters for f in result.facts] == [(RANDY,), (RANDY,)]
    assert sorted(merged.entities[GRAK].links, key=lambda link: link.relation) == [
        lnk(RANDY, "fears", S1), lnk(MILL, "guards", S1), lnk(RANDY, "hates", S1)]
    assert merged.entities[GRAK].facts[0].characters == (RANDY,)
    assert merged.entities[MILL].facts[0].characters == (RANDY, GRAK)
    assert [h.about for h in merged.hooks] == [(RANDY, GRAK), (GRAK, RANDY), (GRAK,)]
    assert merged.hooks[2] == apart
    assert merged.entities["person-bystander"] == bystander


def test_session_logs_name_the_kept_entry_as_created_only_in_its_earliest_session():
    before = (
        replace(lg(S1, "Met person-moonshade-man.", created=(GRAK, MOON), updated=(RANDY,)),
                facts=("f1",), hooks=("hook-a",),
                rejected=(("facts", "unknown_entity", '{"about": "person-moonshade-man"}'),)),
        lg(S2, created=(RANDY, MILL), updated=(GRAK,)),
        lg(S3, updated=(MOON, GRAK, RANDY)),
        lg(S4, created=("place-harbour",), updated=(GRAK,)))
    memory_store = store([person(RANDY, "Randy"), person(MOON, "Moonshade Man"), person(GRAK, "Grak")])

    _, entries = merge(memory_store, before, RANDY, MOON)

    first, second, third, fourth = entries
    assert first == replace(before[0], created=(GRAK, RANDY), updated=())
    assert second == replace(before[1], created=(MILL,), updated=(GRAK, RANDY))
    assert sorted(third.updated) == [GRAK, RANDY]
    assert third == replace(before[2], updated=third.updated)
    assert fourth == before[3]
