"""Names the model copies back with their brackets: the prompt's name list, ingest, and stored aliases."""
from dataclasses import replace

import pytest

from ai_pass_helpers import FakeComplete, block, entity, make_env, reply, run_pass
from memory_fakes import S, facts_of, ingest, make_camp, memory_dir, read_entity, read_hooks
from memory_select_fakes import ent, fct, write_store
from processing_fakes import snapshot

PLAYERS = {"Anthony": "Ra", "Nolan": "Randy", "Jordan": "DM"}
NAMES_HEADER = "- Names used so far. Use one quoted name, never a whole line:"
COPIED_CHAR = "Char (also called: Chalimber, Sothogus)"


@pytest.fixture
def camp(tmp_path):
    return make_camp(tmp_path)


def put(camp, block_obj, folder=None):
    return ingest(camp, folder or camp.s, block_obj, party=PLAYERS)


def second_prompt(tmp_path, entities):
    env = make_env(tmp_path)
    fake = FakeComplete({1: reply(block("Part 1 summary.", entities=entities), 1)})
    run_pass(env, fake)
    return next(call for call in fake.calls if call.index == 2)


def names_listed(user):
    lines = user.split("\n")
    listed = []
    for line in lines[lines.index(NAMES_HEADER) + 1:]:
        if not line.startswith("  - "):
            break
        listed.append(line)
    return listed


def test_the_prompt_lists_each_earlier_name_quoted_on_its_own_line(tmp_path):
    call = second_prompt(tmp_path, [entity("Randy", aliases=("Moonshae man",)),
                                    entity("Thornwick", kind="place")])
    assert names_listed(call.user) == ['  - "Randy"; other names: "Moonshae man"', '  - "Thornwick"']
    assert "(also called" not in call.system + call.user


@pytest.mark.parametrize("char, char_lines", [
    ([entity("Char", aliases=("Sothogus",))], ['  - "Char"; other names: "Sothogus"']),
    ([], []),
], ids=["char_returned_too", "char_not_returned"])
def test_copied_names_in_an_earlier_part_are_not_carried_into_the_next_prompt(tmp_path, char, char_lines):
    call = second_prompt(tmp_path, [
        *char,
        entity("Ra", aliases=("Ra (Anthony)", "Char (also called: Sothogus)", "Sothogus")),
        entity("Randy", aliases=("Moonshae man",)),
        entity("Randy (also called: X)", aliases=("Zed (also called: Moonshae man)", "Moonshae man")),
    ])
    assert sorted(names_listed(call.user)) == sorted(
        [*char_lines, '  - "Ra"', '  - "Randy"; other names: "Moonshae man"'])
    assert "(also called" not in call.user


def cast(camp):
    # Ra's stored player differs from the party settings so each source of "X (player)" is exercised alone.
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Quinn"), ent("person-char", "Char"),
                           ent("person-mira", "Mira"), ent("place-thornwick", "Thornwick")])


def links_of(camp, entity_id):
    return [(link["to"], link["relation"]) for link in read_entity(camp, entity_id).get("link", [])]


def via_about(camp, ref, target):
    result = put(camp, {"facts": [{"about": ref, "text": "Keeps a key."}]})
    assert [f["text"] for f in facts_of(camp, target)] == ["Keeps a key."]
    return result


def via_from(camp, ref, target):
    result = put(camp, {"links": [{"from": ref, "to": "Mira", "relation": "knows"}]})
    assert links_of(camp, target) == [("person-mira", "knows")]
    return result


def via_to(camp, ref, target):
    result = put(camp, {"links": [{"from": "Mira", "to": ref, "relation": "knows"}]})
    assert links_of(camp, "person-mira") == [(target, "knows")]
    return result


def via_known_by(camp, ref, target):
    result = put(camp, {"facts": [{"about": "Thornwick", "text": "The gate sticks.", "known_by": [ref]}]})
    assert [(f["known_by"], f["characters"]) for f in facts_of(camp, "place-thornwick")] == [
        ("characters", [target])]
    return result


def via_hook_about(camp, ref, target):
    result = put(camp, {"hooks": [{"seed": "A door is locked.", "trigger": "Later.", "status": "open",
                                   "about": [ref]}]})
    assert [h["about"] for h in read_hooks(camp)] == [[target]]
    return result


@pytest.mark.parametrize("ref, target", [
    ("Char (also called: Chalimber, Char (also called: Sothogus))", "person-char"),
    ("Ra (Anthony)", "person-ra"),
], ids=["nested_copy", "name_and_player"])
@pytest.mark.parametrize("apply", [via_about, via_from, via_to, via_known_by, via_hook_about])
def test_a_copied_reference_is_applied_to_the_entry_it_names(camp, apply, ref, target):
    cast(camp)
    assert apply(camp, ref, target).rejected == ()


@pytest.mark.parametrize("ref, target", [
    ("char  (Also  Called: Chalimber, Soth", "person-char"),
    ("Ra (Quinn)", "person-ra"),
    ("RA  (anthony) (also called: Sothogus)", "person-ra"),
], ids=["cut_off_in_other_case_and_spacing", "player_of_the_stored_entry", "player_form_inside_a_copy"])
def test_other_shapes_of_a_copied_reference_are_unwrapped_too(camp, ref, target):
    cast(camp)
    assert via_about(camp, ref, target).rejected == ()


def test_a_new_person_is_created_under_the_bare_name_with_only_real_aliases(camp):
    result = put(camp, {"entities": [{"name": "Randy (also called: Moon man)", "kind": "person",
                                      "aliases": ["Randy (Nolan)", "Moonshae man"]}]})
    assert result.rejected == () and result.created == ("person-randy",)
    randy = read_entity(camp, "person-randy")
    assert (randy["name"], randy["aliases"]) == ("Randy", ["Moonshae man"])


BORROWED = [COPIED_CHAR, "Sothogus", "Salune's prince (also called: Prince of Shallumber)",
            "Prince of Shallumber"]


def others():
    return [ent("person-char", "Char"), ent("person-sothogus", "Sothogus"),
            ent("person-salunes-prince", "Salune's prince", aliases=("Prince of Shallumber",))]


def assert_char_still_resolves(camp):
    later = put(camp, {"facts": [{"about": "Char", "text": "Came back."}]}, camp.s2)
    assert later.rejected == ()
    assert [f["text"] for f in facts_of(camp, "person-char")] == ["Came back."]


def test_names_borrowed_from_other_entries_are_not_added_to_a_stored_entry(camp):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony"), *others()])
    result = put(camp, {"entities": [{"name": "Ra", "aliases": BORROWED, "status": "cursed"}]})
    assert result.rejected == () and result.updated == ("person-ra",)
    ra = read_entity(camp, "person-ra")
    assert (ra["status"], ra["aliases"]) == ("cursed", [])
    assert_char_still_resolves(camp)


def test_borrowed_names_neither_pick_the_entry_nor_become_aliases_of_a_new_one(camp):
    write_store(camp.dir, others())
    result = put(camp, {"entities": [{"name": "Ra", "kind": "person",
                                      "aliases": [*BORROWED, "Zed (also called: Y)", "Y"]}]})
    assert result.rejected == () and result.created == ("person-ra",) and result.updated == ()
    assert read_entity(camp, "person-ra")["aliases"] == []
    assert_char_still_resolves(camp)


CAME_BACK = {"about": "Char", "text": "Came back."}


def person(name, *aliases, **fields):
    return {"name": name, "kind": "person", "aliases": list(aliases), **fields}


BORROWING_PASTE = [person("Chalimber"), person("Sothogus"), person("Char", "Chalimber", "Sothogus"),
                   person("Ra", COPIED_CHAR)]


def assert_only_the_first_char_was_ambiguous(result):
    assert [(section, reason) for section, reason, _ in result.rejected] == [("entities", "ambiguous_name")]


def real_char_later_in_the_same_paste(camp):
    result = put(camp, {"entities": [*BORROWING_PASTE, person("Char")], "facts": [CAME_BACK]})
    assert_only_the_first_char_was_ambiguous(result)
    return result, "person-char", "person-ra"


def real_char_in_the_next_session(camp):
    assert_only_the_first_char_was_ambiguous(put(camp, {"entities": BORROWING_PASTE}))
    result = put(camp, {"entities": [person("Char")], "facts": [CAME_BACK]}, camp.s2)
    assert result.rejected == ()
    return result, "person-char", "person-ra"


def real_ra_after_someone_borrowed_the_player_form(camp):
    result = put(camp, {"entities": [person("Gustav", "Ra (Anthony)"), person("Ra")],
                        "facts": [{"about": "Ra", "text": "Came back."}]})
    assert result.rejected == ()
    assert "person-ra" in result.created
    gustav, ra = read_entity(camp, "person-gustav"), read_entity(camp, "person-ra")
    assert (gustav["role"], gustav["player"]) == ("npc", "")
    assert (ra["role"], ra["player"]) == ("pc", "Anthony")
    return result, "person-ra", "person-gustav"


def real_char_after_a_borrowed_name_already_on_disk(camp):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony",
                               aliases=("Char (also called: Sothogus)",))])
    result = put(camp, {"entities": [person("Char")], "facts": [CAME_BACK]})
    assert result.rejected == ()
    return result, "person-char", "person-ra"


@pytest.mark.parametrize("arrive", [real_char_later_in_the_same_paste, real_char_in_the_next_session,
                                    real_ra_after_someone_borrowed_the_player_form,
                                    real_char_after_a_borrowed_name_already_on_disk])
def test_the_real_entry_arriving_after_its_name_was_borrowed_is_its_own_entry(camp, arrive):
    from core.memory_store import load_store
    result, real_id, borrower_id = arrive(camp)
    assert real_id in result.created
    stored = load_store(camp.dir).entities
    assert [f.text for f in stored[real_id].facts] == ["Came back."]
    assert (stored[borrower_id].aliases, stored[borrower_id].facts) == ((), ())


@pytest.mark.parametrize("record", [
    person("Char (also called: Sothogus)", "Sothogus", id="person-ra", status="cursed"),
    person("Char (also called: Sothogus)", "the monk", status="cursed"),
], ids=["reached_by_id", "reached_by_alias"])
def test_a_copied_name_is_never_added_to_the_stored_entry_it_reaches(camp, record):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony", aliases=("the monk",))])
    result = put(camp, {"entities": [record]})
    assert result.rejected == () and result.updated == ("person-ra",) and result.created == ()
    ra = read_entity(camp, "person-ra")
    assert (ra["status"], ra["aliases"]) == ("cursed", ["the monk"])


def owner_shape():
    ra = ent("person-ra", "Ra", role="pc", player="Anthony", status="alive", summary="A paladin.",
             first_seen=S, aliases=("Ra (Anthony)", COPIED_CHAR), facts=(fct("f1", "Swore an oath.", S),))
    moon = ent("person-moonshade-man", "Moonshade Man", summary="A stranger.", first_seen=S,
               aliases=("Moonshame man", "Moonshame man (also called: Moonshade man)"))
    char = ent("person-char", "Char", aliases=("Chalimber",))
    return [ra, moon, char], {"person-ra": (), "person-moonshade-man": ("Moonshame man",),
                              "person-char": ("Chalimber",)}


def owner_shape_without_char():
    entries, aliases = owner_shape()
    return ([e for e in entries if e.id != "person-char"],
            {key: value for key, value in aliases.items() if key != "person-char"})


def copy_of_a_name_no_entry_has():
    return [ent("person-ra", "Ra", aliases=("Zed (also called: Y)",))], {"person-ra": ()}


def plain_repeat_of_another_entry():
    return ([ent("person-ra", "Ra", aliases=("Sothogus", "Char (also called: Sothogus)")),
             ent("person-char", "Char"), ent("person-sothogus", "Sothogus")],
            {"person-ra": ("Sothogus",), "person-char": (), "person-sothogus": ()})


@pytest.mark.parametrize("shape", [owner_shape, owner_shape_without_char, copy_of_a_name_no_entry_has,
                                   plain_repeat_of_another_entry])
def test_stored_copied_aliases_are_cleaned_on_load_and_nothing_else_changes(camp, shape):
    from core.memory_store import load_store
    entries, aliases = shape()
    write_store(camp.dir, entries)
    assert load_store(camp.dir).entities == {e.id: replace(e, aliases=aliases[e.id]) for e in entries}


REAL_ALIASES = ["Vael (the younger)", "Ra (Jordan)", "(also called: Y)"]


def stored_by_ingest(camp):
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony")])
    assert put(camp, {"entities": [{"name": "Ra", "aliases": REAL_ALIASES}]}).rejected == ()
    return read_entity(camp, "person-ra")["aliases"]


def read_by_load(camp):
    from core.memory_store import load_store
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony", aliases=tuple(REAL_ALIASES))])
    return list(load_store(camp.dir).entities["person-ra"].aliases)


@pytest.mark.parametrize("aliases_after", [stored_by_ingest, read_by_load])
def test_brackets_that_are_not_a_copy_are_part_of_the_name(camp, aliases_after):
    assert aliases_after(camp) == REAL_ALIASES


def test_cleaned_aliases_reach_disk_only_when_their_entry_changes(camp):
    from core.memory_store import load_store
    write_store(camp.dir, [ent("person-ra", "Ra", role="pc", player="Anthony", aliases=("Ra (Anthony)",)),
                           ent("person-aurora", "Aurora", role="pc", player="Brittany",
                               aliases=("Aurora (Brittany)",))])
    before = snapshot(camp.root)
    loaded = load_store(camp.dir).entities
    assert (loaded["person-ra"].aliases, loaded["person-aurora"].aliases) == ((), ())
    assert snapshot(camp.root) == before

    aurora_file = memory_dir(camp) / "entities" / "person-aurora.toml"
    aurora_bytes = aurora_file.read_bytes()
    assert put(camp, {"entities": [{"name": "Ra", "status": "dead"}]}).updated == ("person-ra",)
    ra = read_entity(camp, "person-ra")
    assert (ra["status"], ra["aliases"]) == ("dead", [])
    assert aurora_file.read_bytes() == aurora_bytes
