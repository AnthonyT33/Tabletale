"""Deleting an entry: the one marked file, what every reader then sees and what no later notes can bring back."""
import pytest
from ai_pass_helpers import HEAD_MEMORY, FakeComplete, block, entity, fact, make_env, reply, run_pass, section
from memory_edit_fakes import MILL, NOW, PARTY, RANDY, store_of
from memory_entry_fakes import (HAND, OLDER, VARR, backups, changed_names, delete, entry_file, fixture_v,
                                memory_bytes, rename)
from memory_fakes import S, S2, ingest
from memory_select_fakes import ent, write_store


def deleted_ids(campaign):
    return {getattr(item, "id", item) for item in store_of(campaign).deleted}


def add(campaign, kind, name):
    from core.memory_edit import add_entry
    return add_entry(campaign, kind, name, [], "", PARTY, NOW)


def test_a_deleted_entry_is_one_added_line_and_no_reader_sees_it_until_the_line_is_removed(tmp_path):
    from core.memory_audit import audit_memory
    from core.memory_select import memory_for_handoff
    from core.memory_store import load_log
    camp = fixture_v(tmp_path)
    whole = store_of(camp.dir)
    before = memory_bytes(camp.dir)
    original = before[f"entities/{VARR}.toml"]
    assert "**Varr**" in memory_for_handoff(camp.dir, "Then Varr walked in.", "")

    delete(camp.dir, VARR)

    after = memory_bytes(camp.dir)
    assert changed_names(before, after) == {f"entities/{VARR}.toml"}
    marked = after[f"entities/{VARR}.toml"]
    assert marked.replace(b"deleted = true\n", b"", 1) == original
    assert marked.index(b"deleted = true\n") < marked.index(b"[[")
    (copy,) = backups(camp.dir)
    assert copy.name.endswith("-edit")

    store = store_of(camp.dir)
    assert VARR not in store.entities
    assert deleted_ids(camp.dir) == {VARR}
    assert not [link for e in store.entities.values() for link in e.links if link.to == VARR]
    first, second = store.entities[MILL].facts
    assert (first.known_by, first.characters) == ("characters", (RANDY,))
    assert (second.known_by, second.characters) == ("dm", ())
    assert {hook.id: hook.about for hook in store.hooks} == {"hook-flour-debt": (MILL,), "hook-lost-map": ()}
    assert not [p for p in audit_memory(store, load_log(camp.dir), PARTY).proposals if p.missing]
    assert "**Varr**" not in memory_for_handoff(camp.dir, "Then Varr walked in.", "")

    linking = entry_file(camp.dir, HAND).read_bytes()
    delete(camp.dir, HAND)
    linking_marked = entry_file(camp.dir, HAND).read_bytes()
    assert b"deleted = true\n" in linking_marked
    assert linking_marked.replace(b"deleted = true\n", b"", 1) == linking
    entry_file(camp.dir, HAND).write_bytes(linking)

    entry_file(camp.dir, VARR).write_bytes(marked.replace(b"deleted = true\n", b""))

    assert store_of(camp.dir) == whole


BLOCKED_ENTITIES = [
    {"name": "VARR", "kind": "person"},
    {"name": "the Tinker", "kind": "person"},
    {"name": "Varr (also called: Tinker)", "kind": "person"},
    {"id": VARR},
    {"name": "Varr", "kind": "person", "aliases": ["The Mill"]},
]


@pytest.mark.parametrize("session", [S2, OLDER], ids=["later-session", "older-session"])
def test_no_notes_bring_a_deleted_entry_back_under_any_name(tmp_path, session):
    camp = fixture_v(tmp_path)
    delete(camp.dir, VARR)
    folder = camp.dir / "sessions" / session
    folder.mkdir(exist_ok=True)
    marked = entry_file(camp.dir, VARR).read_bytes()
    ids = set(store_of(camp.dir).entities)

    result = ingest(camp, folder, {
        "entities": [*BLOCKED_ENTITIES,
                     {"name": "The Mill", "kind": "place", "aliases": ["Varr", "Old Mill"]},
                     {"name": "Vahr", "kind": "person", "aliases": ["Varr"]}],
        "facts": [{"about": "Varr", "text": "Varr fled."},
                  {"about": "The Mill", "text": "The wheel is broken.", "known_by": ["Varr"]},
                  {"about": "The Mill", "text": "The cellar floods.", "known_by": [VARR, "Randy"]}],
        "links": [{"from": "Varr", "to": "Randy", "relation": "owes"},
                  {"from": "Randy", "to": "Varr", "relation": "fears"}],
        "hooks": [{"seed": "Someone poisons the well.", "about": ["Varr", "The Mill"]}]}, PARTY)

    assert [(part, why) for part, why, _record in result.rejected] == (
        [("entities", "removed_by_hand")] * 5 + [("facts", "removed_by_hand")]
        + [("links", "removed_by_hand")] * 2)
    assert entry_file(camp.dir, VARR).read_bytes() == marked
    store = store_of(camp.dir)
    assert set(store.entities) == ids | {"person-vahr"}
    assert store.entities["person-vahr"].aliases == ()
    assert store.entities[MILL].aliases == ("Old Mill",)
    facts = {f.text: (f.known_by, f.characters) for f in store.entities[MILL].facts}
    assert facts["The wheel is broken."] == ("dm", ())
    assert facts["The cellar floods."] == ("characters", (RANDY,))
    (well,) = [h for h in store.hooks if h.seed == "Someone poisons the well."]
    assert well.about == (MILL,)


def test_a_local_ai_run_over_a_transcript_that_mentions_a_deleted_entry_does_not_add_it_again(tmp_path):
    camp = fixture_v(tmp_path)
    delete(camp.dir, VARR)
    env = make_env(camp.dir.parent, [{"start": 0, "end": 8, "speaker": "Ra", "text": "We must find Varr."}],
                   folder=camp.dir.name)
    marked = entry_file(camp.dir, VARR).read_bytes()
    ids = set(store_of(camp.dir).entities)
    fake = FakeComplete({1: reply(block(
        "They looked for Varr.",
        entities=[entity("Varr", role="npc", status="alive"), entity("Harrowgate", kind="place")],
        facts=[fact("Varr", "Varr hid the gold.", 1)]))})

    result = run_pass(env, fake)

    assert result.outcome == "done"
    assert "**Varr**" not in "\n".join(section(fake.user(1), HEAD_MEMORY))
    assert set(store_of(camp.dir).entities) == ids | {"place-harrowgate"}
    assert entry_file(camp.dir, VARR).read_bytes() == marked


def added_by_hand(camp):
    return VARR, add(camp.dir, "person", "Varr")


def background_saved(camp):
    write_store(camp.dir, [ent("person-ra", "Ra!", first_seen=S)])
    delete(camp.dir, "person-ra")
    marked = entry_file(camp.dir, "person-ra").read_bytes()
    from core.memory_edit import save_background
    save_background(camp.dir, "Ra", "Anthony", "Grew up in the mines.", "", NOW)
    assert entry_file(camp.dir, "person-ra").read_bytes() == marked
    (new_id,) = [e.id for e in store_of(camp.dir).entities.values() if e.name == "Ra"]
    return "person-ra", new_id


def pasted(camp):
    ingest(camp, camp.s2, {"entities": [{"name": "Varr!", "kind": "person"}]}, PARTY)
    (new_id,) = [e.id for e in store_of(camp.dir).entities.values() if e.name == "Varr!"]
    return VARR, new_id


@pytest.mark.parametrize("create", [added_by_hand, background_saved, pasted])
def test_a_new_entry_never_takes_the_file_of_a_deleted_one(tmp_path, create):
    camp = fixture_v(tmp_path)
    delete(camp.dir, VARR)
    marked = entry_file(camp.dir, VARR).read_bytes()

    old_id, new_id = create(camp)

    assert new_id == f"{old_id}-2"
    assert entry_file(camp.dir, VARR).read_bytes() == marked


def add_it_again(camp):
    return add(camp.dir, "person", "Varr"), "person"


def rename_another_to_it(camp):
    rename(camp.dir, HAND, name="Varr")
    return HAND, "faction"


@pytest.mark.parametrize("revive", [add_it_again, rename_another_to_it])
def test_an_entry_the_dm_gives_a_deleted_name_to_receives_the_later_notes(tmp_path, revive):
    camp = fixture_v(tmp_path)
    delete(camp.dir, VARR)
    entity_id, kind = revive(camp)

    result = ingest(camp, camp.s2, {"entities": [{"name": "Varr", "kind": kind, "status": "back"}]}, PARTY)

    assert result.rejected == ()
    assert store_of(camp.dir).entities[entity_id].status == "back"


def refused(camp, entity_id, why, **kw):
    from core.memory_edit import EditError
    before = memory_bytes(camp.dir)
    with pytest.raises(EditError) as caught:
        delete(camp.dir, entity_id, **kw)
    assert caught.value.kind == why
    assert memory_bytes(camp.dir) == before


def a_character_until_setup_drops_them(camp):
    refused(camp, RANDY, "player_character")
    without_randy = {"Anthony": "Ra", "Quinn": "Dungeon Master"}
    delete(camp.dir, RANDY, party=without_randy)
    assert RANDY not in store_of(camp.dir).entities
    ids = set(store_of(camp.dir).entities)

    result = ingest(camp, camp.s2, {"entities": [{"name": "Randy (Nolan)", "kind": "person"}]}, without_randy)

    assert [why for _part, why, _record in result.rejected] == ["removed_by_hand"]
    assert set(store_of(camp.dir).entities) == ids


def a_namesake_beside_the_characters_entry(camp):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony"),
                           ent("person-old-rahim", "Old Rahim", aliases=("Ra",))])
    refused(camp, "person-ra", "player_character")
    delete(camp.dir, "person-old-rahim")
    assert "person-old-rahim" not in store_of(camp.dir).entities


def a_faction_with_a_characters_name(camp):
    write_store(camp.dir, [ent("faction-ra", "Ra")])
    delete(camp.dir, "faction-ra")

    result = ingest(camp, camp.s2, {"entities": [{"name": "Ra", "kind": "person"}]}, PARTY)

    assert result.rejected == ()
    ra = store_of(camp.dir).entities["person-ra"]
    assert (ra.role, ra.player) == ("pc", "Anthony")


def a_game_master_title(camp):
    write_store(camp.dir, [ent("person-dungeon-master", "Dungeon Master")])
    delete(camp.dir, "person-dungeon-master")

    result = ingest(camp, camp.s2, {"entities": [{"name": "Dungeon Master", "kind": "person"}]}, PARTY)

    assert [why for _part, why, _record in result.rejected] == ["removed_by_hand"]
    assert "person-dungeon-master-2" not in store_of(camp.dir).entities


def a_fact_added_since_it_was_shown(camp):
    from core.memory_edit import add_fact
    shown = store_of(camp.dir).entities[VARR]
    add_fact(camp.dir, VARR, "He owns a mule.", "dm", NOW)
    refused(camp, VARR, "changed", shown=shown)
    assert len(store_of(camp.dir).entities[VARR].facts) == 3


@pytest.mark.parametrize("case", [a_character_until_setup_drops_them, a_namesake_beside_the_characters_entry,
                                  a_faction_with_a_characters_name, a_game_master_title,
                                  a_fact_added_since_it_was_shown])
def test_only_a_characters_own_entry_is_protected_from_deleting_and_only_what_was_shown_is_deleted(tmp_path, case):
    case(fixture_v(tmp_path))
