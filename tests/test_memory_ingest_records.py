import json

import pytest
from memory_fakes import (FIRST_SESSION_BLOCK, FIRST_HOOK, S, S2, SAVED_AT, entity_ids, fact, facts_of, ingest,
                          make_camp, memory_dir, read_entity, read_hooks, read_log, write_entity, alignment_table)
from processing_fakes import snapshot


@pytest.fixture
def camp(tmp_path):
    return make_camp(tmp_path)


def dumps(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True)


def about_vael(text, **extra):
    return {"about": "Lord Vael", "text": text, **extra}


SETUP = {"entities": FIRST_SESSION_BLOCK["entities"][:3], "facts": [about_vael("The baron owns the mill.")]}
FIRST_FACT = fact(f"{S}-f1", "The baron owns the mill.")
FACT_RECORDS = [
    about_vael("Has a key."),
    about_vael("Knows a secret.", known_by=["Nobody"]),
    about_vael("Trusts two people.", known_by=["Thorin", "the Baron"]),
    about_vael("Owns a town.", known_by=["Thornwick"]),
    about_vael("Hides.", known_by=[]),
    about_vael("a\n  b"),
    about_vael("  "),
    about_vael("He is the King's bastard.", contradicts="He is the King's cousin."),
    about_vael("the  baron OWNS\tthe mill."),
]
FACT_OUTCOMES = {
    1: ("Has a key.", {}),
    2: "unknown_character",
    3: ("Trusts two people.", {"known_by": "characters", "characters": ["person-thorin", "person-lord-vael"]}),
    4: "unknown_character",
    5: "invalid_record",
    6: ("a b", {}),
    7: "invalid_record",
    8: ("He is the King's bastard.", {"contradicts": "He is the King's cousin."}),
    9: "duplicate_fact",
}


@pytest.mark.parametrize("n", sorted(FACT_OUTCOMES))
def test_each_fact_is_stored_with_defaults_or_rejected_by_its_own_rule(camp, n):
    ingest(camp, camp.s, SETUP)
    result = ingest(camp, camp.s2, {"facts": FACT_RECORDS})
    stored = {f["id"]: f for f in facts_of(camp, "person-lord-vael")}
    assert stored[f"{S}-f1"] == FIRST_FACT
    outcome = FACT_OUTCOMES[n]
    if isinstance(outcome, str):
        assert f"{S2}-f{n}" not in stored
        assert ("facts", outcome, dumps(FACT_RECORDS[n - 1])) in result.rejected
    else:
        text, over = outcome
        assert stored[f"{S2}-f{n}"] == fact(f"{S2}-f{n}", text, session=S2, **over)
        assert all(r[2] != dumps(FACT_RECORDS[n - 1]) for r in result.rejected)


def person_store(camp):
    write_entity(camp, "person-lord-vael", "person", "Lord Vael", aliases=["Rook"])
    write_entity(camp, "person-rook", "person", "Rook", aliases=["Mira"])


COMPANION = {"name": "Zoë the Bard", "kind": "person"}
RESOLUTION_CASES = [
    pytest.param("facts", {"about": "Rook", "text": "t"}, "ambiguous_name", id="a-name-of-one-alias-of-another"),
    pytest.param("facts", {"about": "Nobody", "text": "t"}, "unknown_entity", id="b-unknown-entity"),
    pytest.param("entities", {"name": "Lord Vael", "aliases": ["Mira"]}, "ambiguous_name",
                 id="c-name-and-alias-match-two-entities"),
    pytest.param("entities", {"name": "Lord Vael", "kind": "place"}, "kind_mismatch", id="d-kind-differs"),
    pytest.param("entities", {"name": "Zed"}, "missing_kind", id="e-new-name-without-a-kind"),
    pytest.param("entities", {"id": "../../evil", "name": "Evil", "kind": "person"}, "unknown_id",
                 id="f-block-id-is-never-a-path"),
    pytest.param("entities", "x", "invalid_record", id="g-record-is-not-an-object"),
]


@pytest.mark.parametrize("section, record, reason", RESOLUTION_CASES)
def test_a_record_that_cannot_be_resolved_is_skipped_and_listed_while_the_rest_still_apply(
        camp, tmp_path, section, record, reason):
    person_store(camp)
    kept = {p: p.read_bytes() for p in (memory_dir(camp) / "entities").glob("*.toml")}
    before = set(snapshot(tmp_path))
    block = {"entities": [COMPANION], "facts": []}
    block[section] = [record, *block[section]] if section == "entities" else [record]
    result = ingest(camp, camp.s, block)
    assert result.created == ("person-zoe-the-bard",)
    assert read_entity(camp, "person-zoe-the-bard")["name"] == "Zoë the Bard"
    assert {p: p.read_bytes() for p in kept} == kept
    expected = (section, reason, dumps(record))
    assert result.rejected == (expected,)
    assert read_log(camp)["rejected"] == [{"section": section, "reason": reason, "record": expected[2]}]
    new = set(snapshot(tmp_path)) - before
    assert all(path.startswith("data/Camp/memory/") for path in new)
    assert not any("evil" in path for path in new)


def test_fields_the_app_derives_are_never_taken_from_the_pasted_block(camp):
    write_entity(camp, "person-lord-vael", "person", "Lord Vael", voice="dave-grimble")
    block = {"saved_at": "1999",
             "entities": [{"name": "Thorin", "kind": "person", "role": "npc",
                           "first_seen": "1999-01-01_0000", "player": "Mallory", "voice": "v"},
                          {"name": "Lord Vael", "voice": "", "summary": "Updated."}],
             "facts": [about_vael("A fact.", id="evil", session="1999")],
             "hooks": [{"seed": "A seed.", "session": "1999", "updated": "1999"}]}
    ingest(camp, camp.s, block)
    thorin = read_entity(camp, "person-thorin")
    assert (thorin["first_seen"], thorin["role"], thorin["player"], thorin["voice"]) == (S, "pc", "Dave", "")
    vael = read_entity(camp, "person-lord-vael")
    assert (vael["voice"], vael["summary"]) == ("dave-grimble", "Updated.")
    assert facts_of(camp, "person-lord-vael") == [fact(f"{S}-f1", "A fact.")]
    assert [(h["session"], h["updated"]) for h in read_hooks(camp)] == [(S, S)]
    assert read_log(camp)["saved_at"] == SAVED_AT


def test_a_person_created_as_pc_outside_the_party_keeps_that_role_and_repeating_it_is_a_no_op(camp):
    record = {"name": "Mira", "kind": "person", "role": "pc"}
    first = ingest(camp, camp.s, {"entities": [record]})
    assert first.created == ("person-mira",)
    assert read_entity(camp, "person-mira")["role"] == "pc"
    second = ingest(camp, camp.s2, {"entities": [record]})
    assert second.updated == () and second.created == () and second.rejected == ()
    assert read_entity(camp, "person-mira")["role"] == "pc"


def links_of(camp):
    return [(link["to"], link["relation"]) for link in read_entity(camp, "person-lord-vael").get("link", [])]


@pytest.mark.parametrize("links, reasons, expected", [
    pytest.param([("Lord Vael", "Thornwick", "Rules"), ("Lord Vael", "Thornwick", "rules")], [],
                 [("place-thornwick", "Rules")], id="a-same-link-twice-differing-in-case"),
    pytest.param([("Lord Vael", "Lord Vael", "knows")], ["invalid_record"], [], id="b-link-to-itself"),
    pytest.param([("Lord Vael", "Nowhere", "rules")], ["unknown_entity"], [], id="c-unknown-endpoint"),
])
def test_a_link_is_stored_once_on_its_source_and_a_bad_one_is_rejected(camp, links, reasons, expected):
    block = {"entities": FIRST_SESSION_BLOCK["entities"][:2],
             "links": [{"from": a, "to": b, "relation": r} for a, b, r in links]}
    result = ingest(camp, camp.s, block)
    assert links_of(camp) == expected
    assert [reason for _, reason, _ in result.rejected] == reasons


def after_first(camp):
    ingest(camp, camp.s, FIRST_SESSION_BLOCK)
    return memory_dir(camp) / "hooks.toml"


HOOK_ID = FIRST_HOOK["id"]
HOOK_CASES = [
    pytest.param([{"seed": "the mill  hides a CRYPT.", "status": "paid_off"}], [],
                 [{**FIRST_HOOK, "status": "paid_off", "updated": S2}], id="a-the-same-seed-updates-that-hook"),
    pytest.param([{"id": HOOK_ID, "trigger": "At night."}], [],
                 [{**FIRST_HOOK, "trigger": "At night.", "updated": S2}], id="b-a-known-id-updates-its-trigger"),
    pytest.param([{"id": "hook-nope", "seed": "x"}], ["unknown_id"], [FIRST_HOOK], id="c-unknown-id"),
    pytest.param([{"seed": "New seed.", "status": "done"}], ["invalid_record"], [FIRST_HOOK], id="d-bad-status"),
    pytest.param([{"seed": "New seed.", "about": ["Nobody"]}], ["unknown_entity"], [FIRST_HOOK],
                 id="e-unknown-entity"),
    pytest.param([{"seed": "  "}], ["invalid_record"], [FIRST_HOOK], id="f-blank-seed"),
]


@pytest.mark.parametrize("records, reasons, expected", HOOK_CASES)
def test_a_pasted_hook_updates_or_creates_a_hook_and_a_bad_one_is_rejected(camp, records, reasons, expected):
    after_first(camp)
    result = ingest(camp, camp.s2, {"hooks": records})
    assert read_hooks(camp) == expected
    assert [reason for _, reason, _ in result.rejected] == reasons


def test_two_new_hook_seeds_with_the_same_slug_get_numbered_ids(camp):
    after_first(camp)
    ingest(camp, camp.s2, {"hooks": [{"seed": "X!"}, {"seed": "x?"}]})
    assert [(h["id"], h["seed"], h["status"], h["session"]) for h in read_hooks(camp)[1:]] == [
        ("hook-x", "X!", "open", S2), ("hook-x-2", "x?", "open", S2)]
    assert len(entity_ids(camp)) == 3


ABSENT = [pytest.param(None, id="null"), pytest.param("", id="empty-text")]


@pytest.mark.parametrize("empty", ABSENT)
def test_null_or_empty_role_alignment_and_status_count_as_absent_on_a_new_person(camp, empty):
    ingest(camp, camp.s, SETUP)
    record = {"name": "Mira", "kind": "person", "role": empty, "alignment": empty, "status": empty}

    result = ingest(camp, camp.s2, {"entities": [record]})

    assert result.rejected == ()
    assert result.created == ("person-mira",)
    mira = read_entity(camp, "person-mira")
    assert (mira["role"], mira["status"], mira.get("alignment", [])) == ("npc", "", [])


@pytest.mark.parametrize("record", [
    pytest.param({"alignment": None, "role": None}, id="null-alignment-and-role"),
    pytest.param({"alignment": ""}, id="empty-alignment"),
])
def test_an_empty_alignment_or_role_on_a_new_place_is_accepted_and_its_facts_are_kept(camp, record):
    ingest(camp, camp.s, SETUP)

    result = ingest(camp, camp.s2, {"entities": [{"name": "Docks", "kind": "place", **record}],
                                    "facts": [{"about": "Docks", "text": "It smells of tar."}]})

    assert result.rejected == ()
    assert result.created == ("place-docks",)
    assert [f["text"] for f in facts_of(camp, "place-docks")] == ["It smells of tar."]


def test_null_fields_on_a_known_entity_change_nothing_and_do_not_clear_what_it_already_has(camp):
    path = write_entity(camp, "person-lord-vael", "person", "Lord Vael", status="alive",
                        tables=alignment_table("enemy", S))
    before = path.read_bytes()

    result = ingest(camp, camp.s2, {"entities": [{"name": "Lord Vael", "alignment": None,
                                                   "status": None, "role": None}]})

    assert result.rejected == ()
    assert result.updated == ()
    assert path.read_bytes() == before
    vael = read_entity(camp, "person-lord-vael")
    assert [(a["value"], a["session"]) for a in vael["alignment"]] == [("enemy", S)]
    assert vael["status"] == "alive"


@pytest.mark.parametrize("field, value", [
    pytest.param("alignment", "  ", id="alignment-blank-text"),
    pytest.param("alignment", False, id="alignment-false"),
    pytest.param("alignment", 0, id="alignment-zero"),
    pytest.param("role", "  ", id="role-blank-text"),
    pytest.param("role", False, id="role-false"),
    pytest.param("status", 3, id="status-a-number"),
    pytest.param("summary", None, id="summary-null-is-not-defaulted"),
])
def test_only_null_and_the_empty_text_count_as_absent_every_other_wrong_value_is_still_rejected(
        camp, field, value):
    record = {"name": "Mira", "kind": "person", field: value}

    result = ingest(camp, camp.s, {"entities": [record]})

    assert result.rejected == (("entities", "invalid_record", dumps(record)),)
    assert entity_ids(camp) == []
