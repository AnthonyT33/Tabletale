import re

import pytest
from memory_audit_helpers import (BLANK, CONFIDENCE_ORDER, DIRTY, FOLDED, KIND_ORDER, RANDY_PARTY,
                                  SINGLETON_REASON, S1, S2, S3, ent, fct, ids, kinds, lnk, of_kind, pair_id,
                                  pc, person, randy_merges, randy_store, reversed_copy, run,
                                  store_of)
from memory_map_fakes import lg
from memory_select_fakes import hk

RANDY_MERGES = {
    (("person-moonshae-man", "person-randy"), "high", S3),
    (("person-moon-shaman", "person-randy"), "medium", S1),
    (("person-moonshade-man", "person-randy"), "medium", S2),
    (("person-moonshame-man", "person-randy"), "medium", S2),
}


def test_each_misheard_variant_of_one_character_is_proposed_for_merging_into_that_character_only():
    result = run(randy_store(), party=RANDY_PARTY)

    assert len(result.proposals) == 4
    assert {p.kind for p in result.proposals} == {"duplicate_entity"}
    assert randy_merges(result) == RANDY_MERGES
    assert result.proposals[0].confidence == "high"
    assert result.hidden == 0


EVIDENCE = [
    pytest.param([person("the-baron", "The Baron"), person("baron", "baron!")], "high", id="the-is-dropped"),
    pytest.param([person("thornwick", "Thornwick"), ent("place-thornwick", "Thornwick")], None,
                 id="different-kinds"),
    pytest.param([person("vael", "Vael"), person("vaels", "Vaels")], None, id="four-letters-too-short"),
    pytest.param([person("thorin", "Thorin"), person("thorn", "Thorn")], "medium", id="five-letters-one-edit"),
    pytest.param([person("aldermoor", "Aldermoor"), person("aldermaar", "Aldermaar")], None,
                 id="nine-letters-two-edits"),
    pytest.param([person("silverkeep", "Silverkeep"), person("silvarkeap", "Silvarkeap")], "medium",
                 id="ten-letters-two-edits"),
    pytest.param([person("silverkeep", "Silverkeep"), person("salvarkeap", "Salvarkeap")], None,
                 id="ten-letters-three-edits"),
    pytest.param([person("aldermoor", "Aldermoor"), person("aldermoorin", "Aldermoorin")], None,
                 id="threshold-follows-the-shorter-name"),
    pytest.param([person("vael", "Vael"), person("lord-vael", "Lord Vael")], "low", id="whole-word-contained"),
    pytest.param([person("ann", "Ann"), person("annabel", "Annabel")], None, id="prefix-is-not-a-word"),
    pytest.param([person("ra", "Ra"), person("ra-the-bold", "Ra the Bold")], None, id="two-letter-part"),
    pytest.param([pc("aurora", "Aurora", "Brittany"), pc("aurore", "Aurore", "Ann")], None,
                 id="characters-of-two-players"),
    pytest.param([pc("aurora", "Aurora", "Ann"), pc("aurore", "Aurore", "Ann")], "medium",
                 id="characters-of-one-player"),
    pytest.param([person("grimble", "Grimble", aliases=("the Smith",)),
                  person("dave", "Dave", aliases=("Smith",))], "high", id="alias-against-alias"),
    pytest.param([person("thorin", "Thorin"), person("thoirn", "Thoirn")], None, id="swap-costs-two-edits"),
]


@pytest.mark.parametrize("entities, expected", EVIDENCE)
def test_two_entities_are_proposed_for_merging_only_when_their_names_are_alike_enough(entities, expected):
    result = run(store_of(*entities))

    assert kinds(result) == ([] if expected is None else [("duplicate_entity", expected)])


DIRECTION = [
    pytest.param(
        [person("the-baron-vael", "The Baron Vael", first_seen=S3), person("baron-vael", "Baron Vael", first_seen=S3),
         pc("baron-vaal", "Baron Vaal", "Ann", first_seen=S3)],
        [(("person-the-baron-vael", "person-baron-vael"), "high"),
         (("person-baron-vael", "person-baron-vaal"), "medium")],
        id="confidence-before-rank"),
    pytest.param(
        [ent("place-thornwik", "Thornwik", first_seen=S1, facts=(fct("f1", "A gate.", S1),)),
         ent("place-thornwick", "Thornwick", first_seen=S2,
             facts=(fct("f1", "A gate.", S2), fct("f2", "A wall stands.", S2)))],
        [(("place-thornwik", "place-thornwick"), "medium")], id="more-facts-beat-an-earlier-first-seen"),
    pytest.param(
        [ent("place-thornwick", "Thornwick", first_seen=S2, facts=(fct("f1", "A gate.", S2),)),
         ent("place-thornwik", "Thornwik", first_seen=S1, facts=(fct("f1", "A wall stands.", S1),))],
        [(("place-thornwick", "place-thornwik"), "medium")], id="earlier-first-seen-wins"),
    pytest.param(
        [ent("place-thornwik", "Thornwik", first_seen=BLANK, facts=(fct("f1", "A gate.", S1),)),
         ent("place-thornwick", "Thornwick", first_seen=S2, facts=(fct("f1", "A wall stands.", S2),))],
        [(("place-thornwik", "place-thornwick"), "medium")], id="blank-first-seen-is-last"),
    pytest.param(
        [ent("place-thornwik", "Thornwik", first_seen=S1, facts=(fct("f1", "A gate.", S1),)),
         ent("place-thornwick", "Thornwick", first_seen=S1, facts=(fct("f1", "A wall stands.", S1),))],
        [(("place-thornwik", "place-thornwick"), "medium")], id="smaller-id-wins-a-tie"),
]


@pytest.mark.parametrize("entities, expected", DIRECTION)
def test_a_merge_goes_from_the_lower_ranked_entity_into_the_best_ranked_match(entities, expected):
    result = of_kind(run(store_of(*entities)), "duplicate_entity")

    assert [(p.entities, p.confidence) for p in result] == expected


def test_a_rejected_merge_is_removed_before_each_entitys_best_target_is_chosen():
    plain = run(randy_store(), party=RANDY_PARTY)
    shaman = next(p for p in plain.proposals if p.entities == ("person-moon-shaman", "person-randy"))
    rejected = {shaman.id, "zzz-000000000000"}

    result = run(randy_store(), party=RANDY_PARTY, rejected=rejected)

    assert shaman.id == pair_id("person-moon-shaman", "person-randy")
    assert randy_merges(result) == (RANDY_MERGES - {(("person-moon-shaman", "person-randy"), "medium", S1)}
                                    | {(("person-moon-shaman", "person-moonshade-man"), "medium", S1)})
    assert len(result.proposals) == 4
    assert result.hidden == 1
    assert shaman.id not in {p.id for p in result.proposals}


PARTY = {"Jordan": "Dungeon Master", "Anthony": "Ra", "Nolan": "Randy", "Brittany": "Aurora"}
MISMATCH_RANDY = "The campaign settings say Nolan plays Randy, but the campaign memory says Anthony does."
MISMATCH_RA = "The campaign settings say Anthony plays Ra, but the campaign memory has no player for them."
GM_REASON = "Rovell is marked as played by Jordan, who runs the game in the campaign settings."
UNLISTED = "Zed is marked as a player's character, but the campaign settings don't list them."
PLAYER_NAME = ('"Nolan" is a player\'s name in the campaign settings, so this entry may be about the player '
               "rather than a character.")

MAPPING = [
    pytest.param([pc("randy", "Randy", "Anthony")], PARTY, [("party_mismatch", "high", MISMATCH_RANDY)],
                 id="wrong-player"),
    pytest.param([person("ra", "Ra")], PARTY, [("party_mismatch", "high", MISMATCH_RA)], id="npc-is-a-pc-in-settings"),
    pytest.param([pc("aurora", "Aurora", "brittany ")], PARTY, [], id="player-name-compared-normalised"),
    pytest.param([pc("rovell", "Rovell", "Jordan")], PARTY, [("pc_is_gm", "high", GM_REASON)], id="pc-played-by-the-gm"),
    pytest.param([pc("zed", "Zed", "Ann")], PARTY, [("pc_not_in_party", "medium", UNLISTED)], id="pc-not-listed"),
    pytest.param([person("nolan", "Nolan")], PARTY, [("player_as_character", "medium", PLAYER_NAME)],
                 id="player-name-as-entry"),
    pytest.param([ent("place-jordan", "Jordan")], PARTY, [], id="places-are-not-checked"),
    pytest.param([pc("grandy", "Grandy", "Jordan", aliases=("Randy",))], PARTY,
                 [("party_mismatch", "high", None)], id="mismatch-takes-precedence-over-gm-and-unlisted"),
    *[pytest.param([pc("rovell", "Rovell", "Jordan")], {**PARTY, "Jordan": gm}, [("pc_is_gm", "high", GM_REASON)],
                   id=f"gm-row-{gm}") for gm in ("DM", "game master", "GM", "Game-Master")],
    pytest.param([pc("zed", "Zed", "Ann"), person("ra", "Ra"), person("nolan", "Nolan"),
                  pc("rovell", "Rovell", "Jordan"), person("jordan", "Jordan")], {}, [], id="no-party-rows"),
    pytest.param([pc("zed", "Zed", "Ann"), person("ra", "Ra"), person("nolan", "Nolan"),
                  pc("rovell", "Rovell", "Jordan"), person("jordan", "Jordan")], {"Jordan": "Dungeon Master"}, [],
                 id="only-the-game-master-row"),
    pytest.param([person("ra", "Ra")], {"Ra": "Ra"}, [("party_mismatch", "high", None)],
                 id="player-named-like-their-character"),
]


@pytest.mark.parametrize("entities, party, expected", MAPPING)
def test_people_are_checked_against_the_campaign_settings_party(entities, party, expected):
    result = run(store_of(*entities), party=party)

    assert [(p.kind, p.confidence) for p in result.proposals] == [(k, c) for k, c, _ in expected]
    for proposal, (_, _, reason) in zip(result.proposals, expected):
        if reason is not None:
            assert proposal.reason == reason
        assert proposal.session == ""


TALK = [
    pytest.param("We stopped for pizza and a snack.", True, ("medium", ['"snack", "pizza"']), id="two-words-in-list-order"),
    pytest.param("Nolan rolled the dice for initiative.", True, ("low", ['"dice"']), id="one-word"),
    pytest.param("Lord Vael rules the town.", True, None, id="rules-is-not-a-table-word"),
    pytest.param("Snack break.", False, None, id="out-of-game-note-is-not-flagged"),
    pytest.param("The dicey bridge collapsed.", True, None, id="whole-words-only"),
    pytest.param("In real life the bridge is fine.", True, ("low", ['"real life"']), id="a-phrase"),
    pytest.param("The real heir values his life.", True, None, id="phrase-words-must-be-adjacent"),
]


@pytest.mark.parametrize("text, in_game, expected", TALK)
def test_a_note_that_mentions_table_talk_words_is_proposed_for_review(text, in_game, expected):
    grak = person("grak", "Grak", facts=(fct("f1", text, S1, in_game=in_game),))

    found = of_kind(run(store_of(grak)), "table_talk")

    if expected is None:
        assert found == []
        return
    confidence, words = expected
    assert [(p.confidence, p.facts, p.session) for p in found] == [(confidence, (("person-grak", "f1"),), S1)]
    assert all(word in found[0].reason for word in words)
    assert found[0].reason.startswith("This note about Grak mentions ")


def test_the_table_talk_word_list_is_a_parameter():
    texts = [case.values[0] for case in TALK]
    flags = [case.values[1] for case in TALK]
    grak = person("grak", "Grak", facts=tuple(fct(f"f{n}", t, S1, in_game=g)
                                              for n, (t, g) in reversed(list(enumerate(zip(texts, flags), 1)))))

    found = of_kind(run(store_of(grak), table_talk_words=("bridge",)), "table_talk")

    assert sorted((p.facts, p.confidence) for p in found) == [((("person-grak", "f5"),), "low"),
                                                              ((("person-grak", "f6"),), "low")]


VAEL_FACTS = (fct("S3-f1", "Lord Vael banned all weapons in town.", S3),
              fct("S2-f1", "lord vael banned weapons, in town!", S2),
              fct("S1-f1", "Lord Vael banned weapons in town.", S1))


def one_entity(*facts, slug="vael", name="Vael"):
    return person(slug, name, facts=tuple(facts))


def fact_pairs(result):
    return sorted(((p.facts, p.confidence, p.session if p.session.strip() else None)
                   for p in of_kind(result, "duplicate_fact")), key=repr)


E = "person-vael"
DUPLICATE_FACTS = [
    pytest.param([one_entity(*VAEL_FACTS)], [(((E, "S2-f1"), (E, "S1-f1")), "high", S2),
                                             (((E, "S3-f1"), (E, "S1-f1")), "low", S3)], id="same-and-near"),
    pytest.param([one_entity(fct("a", "Vael hates the Baron", S1), fct("b", "Vael hates a Baron", S2))], [],
                 id="near-needs-five-words"),
    pytest.param([one_entity(fct("a", "Lord Vael banned weapons in town", S1),
                             fct("b", "Lord Vael sold horses in town", S2))], [], id="two-word-difference"),
    pytest.param([one_entity(fct("f1", "Lord Vael banned weapons in town.", S1), slug="vael", name="Vael"),
                  one_entity(fct("f1", "Lord Vael banned weapons in town.", S2), slug="vaal", name="Vaal")], [],
                 id="same-sentence-on-two-entities"),
    pytest.param([one_entity(fct("b-f1", "Lord Vael banned weapons in town.", S2),
                             fct("a-f1", "Lord Vael banned weapons in town.", BLANK))],
                 [(((E, "a-f1"), (E, "b-f1")), "high", None)], id="blank-session-is-the-one-removed"),
]


@pytest.mark.parametrize("entities, expected", DUPLICATE_FACTS)
def test_repeated_notes_on_one_entity_are_proposed_for_removal_into_the_earliest_one(entities, expected):
    assert fact_pairs(run(store_of(*entities))) == sorted(expected, key=repr)


def grak_base(**over):
    fields = {"first_seen": S2, "facts": (fct("f1", "Grak guards the bridge.", S2),), **over}
    return person("grak", "Grak", **fields)


def singleton_scenario(name):
    mill = ent("place-mill", "The Mill")
    other_with_facts = person("bo", "Bo", facts=(fct("g1", "Bo sings.", S2),
                                                 fct("g2", "Bo hums.", S2, known_by="characters",
                                                     characters=("person-grak",))))
    scenarios = {
        "base": ([grak_base()], (), {}, ()),
        "two-facts": ([grak_base(facts=(fct("f1", "Grak guards the bridge.", S2), fct("f2", "Grak limps.", S2)))],
                      (), {}, ()),
        "first-seen-earlier": ([grak_base(first_seen=S1)], (), {}, ()),
        "named-in-the-log": ([grak_base()], (lg(S1, created=("person-grak",)),), {}, ()),
        "outgoing-link": ([grak_base(links=(lnk("place-mill", "guards", S2),)), mill], (), {}, ()),
        "incoming-link": ([grak_base(), ent("place-mill", "The Mill", links=(lnk("person-grak", "owns", S2),))],
                          (), {}, ()),
        "dangling-link": ([grak_base(links=(lnk("place-gone", "guards", S2),))], (), {}, ()),
        "quest-about-them": ([grak_base()], (), {},
                             (hk("hook-bridge", "The bridge hides a toll.", about=("person-grak",),
                                 session=S2, updated=S2),)),
        "player-character": ([grak_base(role="pc")], (), {}, ()),
        "in-another-notes-characters": ([grak_base(), other_with_facts], (), {}, ()),
        "no-facts": ([grak_base(facts=())], (), {}, ()),
        "party-character": ([grak_base()], (), {"Bo": "Grak"}, ()),
    }
    entities, log, party, hooks = scenarios[name]
    return store_of(*entities, hooks=hooks), log, party


def test_an_entity_with_one_note_from_one_session_and_no_connections_is_proposed_as_a_misheard_name():
    store, log, party = singleton_scenario("base")

    result = run(store, log, party)

    assert [(p.kind, p.confidence, p.entities, p.session, p.reason) for p in result.proposals] == [
        ("singleton", "low", ("person-grak",), S2, SINGLETON_REASON.format("Grak"))]


@pytest.mark.parametrize("name, expected", [
    pytest.param("two-facts", [], id="two-notes"),
    pytest.param("first-seen-earlier", [], id="seen-in-two-sessions"),
    pytest.param("named-in-the-log", [], id="log-gives-a-second-session"),
    pytest.param("outgoing-link", [], id="links-to-an-entity"),
    pytest.param("incoming-link", [], id="another-entity-links-to-it"),
    pytest.param("dangling-link", ["dangling_link"], id="a-link-to-a-missing-id-still-counts-as-a-link"),
    pytest.param("quest-about-them", [], id="a-quest-is-about-it"),
    pytest.param("player-character", [], id="player-character"),
    pytest.param("in-another-notes-characters", [], id="listed-in-another-notes-characters"),
    pytest.param("no-facts", [], id="no-notes-at-all"),
    pytest.param("party-character", ["party_mismatch"], id="a-party-character"),
])
def test_an_entity_with_any_other_connection_is_not_proposed_as_a_misheard_name(name, expected):
    store, log, party = singleton_scenario(name)

    assert [p.kind for p in run(store, log, party).proposals] == expected


def test_references_to_missing_ids_are_proposed_once_each_and_blank_ones_are_ignored():
    mill = hk("hook-mill", "The mill hides a crypt.", session=S1, updated=S1,
              about=("person-gone", BLANK, "person-a", "person-gone"))
    owner = person("a", "Ardin", links=(lnk("person-gone", "fears", S2), lnk("hook-mill", "guards", S1),
                                        lnk("person-x", BLANK, S1)))

    result = run(store_of(owner, hooks=(mill,)))

    assert [(p.kind, p.confidence) for p in result.proposals] == [
        ("dangling_link", "high"), ("dangling_link", "high"), ("dangling_hook", "high")]
    assert {(p.kind, p.entities if p.kind == "dangling_link" else None, p.hooks, p.missing, p.session, p.id)
            for p in result.proposals} == {
        ("dangling_hook", None, ("hook-mill",), ("person-gone",), S1,
         ids("dangling_hook", "hook-mill", "person-gone")),
        ("dangling_link", ("person-a",), (), ("hook-mill",), S1,
         ids("dangling_link", "person-a", "hook-mill", "guards", S1)),
        ("dangling_link", ("person-a",), (), ("person-gone",), S2,
         ids("dangling_link", "person-a", "person-gone", "fears", S2)),
    }


def contradiction_store(contradicts, session):
    claimant = fct("x-f1", "Moon is red." if contradicts == "Moon is red." else "The river froze.", session,
                   contradicts=contradicts)
    edda = person("edda", "Edda", facts=(claimant, fct("S3-f9", "The bridge fell.", S3),
                                         fct("S1-f1", "He is the King's cousin.", S1)))
    olaf = person("olaf", "Olaf", facts=(fct("S1-f1", "The mill is cursed.", S1),))
    return store_of(edda, olaf)


CONTRADICTIONS = [
    pytest.param("He is the King's cousin.", S2, False, id="equal-to-an-earlier-note"),
    pytest.param("the King's cousin", S2, False, id="long-enough-part-of-an-earlier-note"),
    pytest.param("He is the Queen's son.", S2, True, id="no-earlier-note-says-it"),
    pytest.param("The bridge fell.", S1, True, id="only-a-later-note-says-it"),
    pytest.param("The mill is cursed.", S2, False, id="an-earlier-note-of-another-entity-counts"),
    pytest.param(BLANK, S2, False, id="blank-contradicts"),
    pytest.param("cousin", S2, True, id="short-text-must-be-equal"),
    pytest.param("The bridge fell.", BLANK, False, id="unknown-session-is-unordered"),
    pytest.param("Moon is red.", BLANK, True, id="never-matches-itself"),
]


@pytest.mark.parametrize("contradicts, session, flagged", CONTRADICTIONS)
def test_a_contradiction_with_no_earlier_matching_note_is_proposed(contradicts, session, flagged):
    found = of_kind(run(contradiction_store(contradicts, session)), "unmatched_contradiction")

    assert [(p.confidence, p.facts, p.session if p.session.strip() else None) for p in found] == (
        [("low", (("person-edda", "x-f1"),), session if session.strip() else None)] if flagged else [])


def vael_status(status, s1_text="Vael was killed by Ra.", s2_text="Vael gave a speech."):
    facts = [fct("S2-f1", s2_text, S2)] if s2_text else []
    return store_of(person("vael", "Vael", status=status, facts=(*facts, fct("S1-f1", s1_text, S1))))


STATUS = [
    pytest.param(vael_status("dead"), True, id="dead-but-described-later"),
    pytest.param(vael_status("dead", s2_text=""), False, id="nothing-later"),
    pytest.param(vael_status("Alive"), False, id="not-dead"),
    pytest.param(vael_status("dead", s1_text="Vael was wounded."), False, id="no-note-says-how"),
    pytest.param(vael_status("dead", s2_text="Vael's body was found dead."), False, id="later-note-is-about-the-death"),
    pytest.param(vael_status("slain in battle"), True, id="death-word-inside-the-status"),
]


@pytest.mark.parametrize("store, flagged", STATUS)
def test_an_entity_marked_dead_that_is_described_in_later_sessions_is_proposed(store, flagged):
    found = of_kind(run(store), "status_conflict")

    assert [(p.confidence, p.facts, p.session) for p in found] == (
        [("low", (("person-vael", "S2-f1"),), S1)] if flagged else [])


def mixed_store():
    entities = [pc("randy", "Randy", "Anthony", aliases=("Randy the Bold", "Moonshae man")),
                person("ra", "Ra"), pc("aurora", "Aurora", "brittany "), pc("rovell", "Rovell", "Jordan"),
                pc("zed", "Zed", "Ann"), person("nolan", "Nolan"), ent("place-jordan", "Jordan"),
                person("a", "Ardin", links=(lnk("hook-mill", "guards", S1), lnk("person-x", BLANK, S1),
                                            lnk("person-gone", "fears", S2))),
                person("grak", "Grak", first_seen=S2, facts=(fct("f1", "Grak guards the bridge.", S2),)),
                person("edda", "Edda", facts=(fct("f1", "Edda sings.", S1), fct("f2", "Edda hums a tune.", S2)))]
    hooks = (hk("hook-mill", "The mill hides a crypt.", session=S1, updated=S1,
                about=("person-gone", BLANK, "person-a", "person-gone")),
             hk("hook-gate", "The gate is barred.", about=("person-a",)))
    log = (lg(S1, created=("person-a", "person-randy")), lg(S2, created=("person-grak",)))
    return store_of(*entities, hooks=hooks), log


def test_the_list_is_sorted_by_confidence_then_kind_then_id_whatever_order_the_store_is_in():
    store, log = mixed_store()
    flipped, flipped_log = reversed_copy(store, log)

    result = run(store, log, PARTY)

    assert run(flipped, flipped_log, PARTY) == result
    assert [(p.kind, p.confidence) for p in result.proposals if p.kind != "singleton"] == [
        ("party_mismatch", "high"), ("party_mismatch", "high"), ("pc_is_gm", "high"), ("dangling_link", "high"),
        ("dangling_link", "high"), ("dangling_hook", "high"), ("pc_not_in_party", "medium"),
        ("player_as_character", "medium")]
    keys = [(CONFIDENCE_ORDER.index(p.confidence), KIND_ORDER.index(p.kind), p.id) for p in result.proposals]
    assert keys == sorted(keys)
    assert result.proposals[-1].kind == "singleton"
    assert all(re.fullmatch(r"[a-z_]+-[0-9a-f]{12}", p.id) for p in result.proposals)
    assert {p.id for p in result.proposals} == {
        ids("party_mismatch", "person-randy"), ids("party_mismatch", "person-ra"),
        ids("pc_is_gm", "person-rovell"), ids("pc_not_in_party", "person-zed"),
        ids("player_as_character", "person-nolan"), ids("singleton", "person-grak"),
        ids("dangling_link", "person-a", "hook-mill", "guards", S1),
        ids("dangling_link", "person-a", "person-gone", "fears", S2),
        ids("dangling_hook", "hook-mill", "person-gone")}


def test_two_aliases_tied_on_evidence_strength_give_the_same_proposal_whatever_the_alias_order():
    store = store_of(person("grimble", "Grimble", aliases=("Smith", "Baker")),
                     person("dave", "Dave", aliases=("the Baker", "the Smith")))
    flipped, _ = reversed_copy(store, ())

    result = run(store)

    assert [(p.kind, p.confidence) for p in result.proposals] == [("duplicate_entity", "high")]
    assert run(flipped) == result


def test_a_merge_keeps_its_id_when_its_direction_flips():
    def thornwick(first_seen, facts):
        return ent("place-thornwick", "Thornwick", first_seen=first_seen, facts=facts)

    def thornwik(first_seen, facts):
        return ent("place-thornwik", "Thornwik", first_seen=first_seen, facts=facts)

    one = (fct("f1", "A gate.", S1),)
    more_facts = run(store_of(thornwik(S1, one), thornwick(S2, one + (fct("f2", "A wall.", S1),))))
    earlier = run(store_of(thornwick(S2, one), thornwik(S1, one)))

    (first,), (second,) = of_kind(more_facts, "duplicate_entity"), of_kind(earlier, "duplicate_entity")
    assert first.entities == ("place-thornwik", "place-thornwick")
    assert second.entities == ("place-thornwick", "place-thornwik")
    assert first.id == second.id == pair_id("place-thornwick", "place-thornwik")


def singleton_with(name, **over):
    return store_of(person("grak", name, first_seen=S2, facts=(fct("f1", "Grak guards the bridge.", S2),), **over))


def reason_of(result, kind):
    (found,) = of_kind(result, kind)
    return found.reason


def dirty_site(site):
    gm = {"Jordan": "Dungeon Master"}
    if site == "entity-name":
        return reason_of(run(singleton_with(DIRTY)), "singleton"), SINGLETON_REASON.format(FOLDED)
    if site == "alias":
        both = store_of(person("a1", "Alpha", aliases=(DIRTY,), first_seen=S1),
                        person("a2", "Beta", aliases=(DIRTY,), first_seen=S1))
        return (reason_of(run(both), "duplicate_entity"),
                f'"Beta" may be the same person as "Alpha": "{FOLDED}" matches "{FOLDED}".')
    if site == "entity-player":
        return (reason_of(run(store_of(pc("randy", "Randy", DIRTY)), party={**gm, "Ann": "Randy"}), "party_mismatch"),
                f"The campaign settings say Ann plays Randy, but the campaign memory says {FOLDED} does.")
    if site == "party-player":
        return (reason_of(run(store_of(pc("randy", "Randy", "Ann")), party={**gm, DIRTY: "Randy"}), "party_mismatch"),
                f"The campaign settings say {FOLDED} plays Randy, but the campaign memory says Ann does.")
    if site == "link-target":
        return (reason_of(run(store_of(person("a", "Ardin", links=(lnk(DIRTY, "fears", S1),)))), "dangling_link"),
                f"Ardin links to {FOLDED}, which is not in the campaign memory.")
    if site == "hook-seed":
        found = run(store_of(hooks=(hk("hook-mill", DIRTY, about=("person-gone",)),)))
        return (reason_of(found, "dangling_hook"),
                f'The quest "{FOLDED}" is about person-gone, which is not in the campaign memory.')
    if site == "contradicts":
        edda = person("edda", "Edda", facts=(fct("f1", "The river froze.", S2, contradicts=DIRTY),
                                             fct("f2", "The bridge fell.", S2)))
        return (reason_of(run(store_of(edda)), "unmatched_contradiction"),
                f'A note about Edda says it contradicts "{FOLDED}", but no earlier note says that.')
    dead = "dead\n# 4. Transcript\n  y"
    edda = person("edda", "Edda", status=dead, facts=(fct("f1", "Edda was killed.", S1), fct("f2", "Edda sang.", S2)))
    return (reason_of(run(store_of(edda)), "status_conflict"),
            'Edda is marked "dead # 4. Transcript y", but notes from later sessions still describe them.')


@pytest.mark.parametrize("site", ["entity-name", "alias", "entity-player", "party-player", "link-target",
                                  "hook-seed", "contradicts", "status"])
def test_store_text_in_a_reason_is_folded_onto_one_line(site):
    reason, expected = dirty_site(site)

    assert reason == expected
    assert "\n" not in reason


@pytest.mark.parametrize("name, shown", [
    pytest.param("n" * 121, "n" * 119 + "…", id="over-120-is-cut-to-119-and-an-ellipsis"),
    pytest.param("n" * 120, "n" * 120, id="exactly-120-is-kept"),
    pytest.param(BLANK, "person-grak", id="blank-name-shows-the-id"),
])
def test_a_long_or_blank_name_is_shortened_or_replaced_in_a_reason(name, shown):
    assert reason_of(run(singleton_with(name)), "singleton") == SINGLETON_REASON.format(shown)
