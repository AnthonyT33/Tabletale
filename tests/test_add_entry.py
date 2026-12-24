"""Adding a person, place or faction by hand: what is written, what later runs do with it and what is refused."""
import pytest
from memory_edit_fakes import NOW, PARTY, fail_replacing, files_under, fixture_n, store_of
from memory_fakes import S, ingest, make_camp
from memory_select_fakes import break_memory, ent, write_store
from storage_fakes import snapshot

SUMMARY = "Players of  music.\r\nAnd spies."


def add(campaign_dir, kind, name, other_names=(), summary="", party=PARTY):
    from core.memory_edit import add_entry
    return add_entry(campaign_dir, kind, name, list(other_names), summary, party, NOW)


@pytest.mark.parametrize("kind", ["person", "place", "faction"])
def test_an_added_entry_is_one_new_file_holding_what_was_typed_and_nothing_else(tmp_path, kind):
    from core.memory_store import Entity
    camp = fixture_n(tmp_path)
    memory = camp.dir / "memory"
    before = files_under(memory)

    new_id = add(camp.dir, kind, "The\r\n Harpers", ["Harpers", "  ", "the harpers", "HARPERS", "Moon Circle"],
                 SUMMARY)

    assert new_id == f"{kind}-the-harpers"
    after = files_under(memory)
    assert set(after) - set(before) == {f"entities/{new_id}.toml"}
    assert {name: after[name] for name in before} == before
    assert store_of(camp.dir).entities[new_id] == Entity(
        id=new_id, kind=kind, name="The Harpers", aliases=("Harpers", "Moon Circle"),
        role="npc" if kind == "person" else "", summary="Players of music. And spies.", by_hand=("summary",))
    (copy,) = (camp.dir / "memory_backups").iterdir()
    assert copy.name.endswith("-edit")
    assert files_under(copy) == before

    bare = add(camp.dir, kind, "Grey Company")

    assert b"by_hand" not in (memory / "entities" / f"{bare}.toml").read_bytes()


def test_adding_needs_no_memory_yet_never_overwrites_a_file_and_saves_bare_names(tmp_path):
    empty = tmp_path / "Empty"
    empty.mkdir()

    first = add(empty, "place", "Harrowgate")

    assert store_of(empty).entities[first].name == "Harrowgate"
    assert not list((empty / "memory_backups").glob("*"))

    camp = write_store(tmp_path / "Camp", [ent("place-mill-town", "Mill-Town")])
    old = camp / "memory" / "entities" / "place-mill-town.toml"
    before = old.read_bytes()

    second = add(camp, "place", "Mill Town")

    assert second == "place-mill-town-2"
    assert old.read_bytes() == before

    quarry = add(camp, "place", "Quarry (also called: Pit)", ["Deep Cut (also called: Hole)"])

    saved = store_of(camp).entities[quarry]
    assert (saved.name, saved.aliases) == ("Quarry", ("Deep Cut",))


def test_the_ai_is_shown_an_added_entry_by_its_other_name_and_later_sessions_build_on_it(tmp_path):
    from core.memory_select import memory_for_handoff
    camp = make_camp(tmp_path)
    summary = "Rules Harrowgate and hides that he is broke."
    new_id = add(camp.dir, "person", "Baron Aldric Voss", ["Voss"], summary)

    shown = memory_for_handoff(camp.dir, "Then Voss arrived.", "")

    assert "**Baron Aldric Voss**" in shown
    assert f"Summary: {summary}" in shown

    result = ingest(camp, camp.s, {
        "entities": [{"name": "Voss", "kind": "person", "status": "missing", "summary": "A tired noble."}],
        "facts": [{"about": "voss", "text": "Voss sold the manor.", "known_by": "party"}]})

    assert result.rejected == ()
    entities = store_of(camp.dir).entities
    assert list(entities) == [new_id]
    voss = entities[new_id]
    assert (voss.name, voss.summary, voss.status) == ("Baron Aldric Voss", summary, "missing")
    assert [(f.text, f.session) for f in voss.facts] == [("Voss sold the manor.", S)]


TAKEN = [
    pytest.param("place", "the  MILL", [], "exists", {"the MILL"}, "place-mill", id="case-and-spacing"),
    pytest.param("faction", "The Mill", [], "exists", {"The Mill"}, "place-mill", id="another-kind"),
    pytest.param("person", "The Hand", [], "exists", {"The Hand"}, "faction-black-hand", id="a-stored-alias"),
    pytest.param("person", "Old Watch", ["The Mill"], "exists", {"The Mill"}, "place-mill",
                 id="a-typed-other-name"),
    pytest.param("place", "The Mill (also called: Old Mill)", [], "exists",
                 {"The Mill", "The Mill (also called: Old Mill)"}, "place-mill", id="copied-form"),
    pytest.param("place", "Ra", [], "player_character", {"Ra"}, None, id="character-without-an-entry"),
    pytest.param("faction", "Sun Temple", ["ra"], "player_character", {"ra"}, None,
                 id="character-as-another-name"),
    pytest.param("person", "Ra (Anthony)", [], "player_character", {"Ra", "Ra (Anthony)"}, None,
                 id="character-with-its-player"),
    pytest.param("person", "Randy", [], "player_character", {"Randy"}, None, id="character-with-an-entry"),
]


@pytest.mark.parametrize("kind, name, other_names, why, typed, entry_id", TAKEN)
def test_a_taken_name_is_refused_saying_which_and_nothing_changes(
        tmp_path, kind, name, other_names, why, typed, entry_id):
    from core.memory_edit import EditError
    camp = fixture_n(tmp_path)
    before = snapshot(camp.dir)

    with pytest.raises(EditError) as caught:
        add(camp.dir, kind, name, other_names)

    assert caught.value.kind == why
    assert caught.value.typed in typed
    if why == "exists":
        assert caught.value.entry_id == entry_id
    assert snapshot(camp.dir) == before


def damaged(camp, patch):
    break_memory(camp.dir)


def no_copy(camp, patch):
    (camp.dir / "memory_backups").write_bytes(b"a file where the copies go")


def no_write(camp, patch):
    fail_replacing(patch, lambda path: path.parent.name == "entities")


NAME, OTHERS, TEXT = "n" * 100, ["a" * 150, "b" * 148], "s" * 300
LIMITS = [
    pytest.param("  \r\n ", [], "", None, "blank", id="blank-name"),
    pytest.param(NAME + "n", [], "", None, "too_long", id="name-101"),
    pytest.param("Watch", ["a" * 150, "b" * 149], "", None, "too_long", id="other-names-301"),
    pytest.param("Watch", [], TEXT + "s", None, "too_long", id="summary-301"),
    pytest.param("Watch", [], "", damaged, "memory_file_unusable", id="damaged-memory"),
    pytest.param("Watch", [], "", no_copy, "not_saved", id="failed-copy"),
    pytest.param("Watch", [], "", no_write, "not_saved", id="failed-write"),
    pytest.param(f"  {NAME}  ", [], "", None, None, id="name-100"),
    # the repeat would put the joined names over the limit if it were counted
    pytest.param("Watch", [*OTHERS, "A" * 150], "", None, None, id="other-names-300"),
    pytest.param("Watch", [], f" {TEXT}\r\n", None, None, id="summary-300"),
]


@pytest.mark.parametrize("name, other_names, summary, sabotage, why", LIMITS)
def test_an_entry_is_saved_up_to_each_limit_and_otherwise_refused_with_memory_untouched(
        tmp_path, monkeypatch, name, other_names, summary, sabotage, why):
    from core.memory_edit import EditError
    from core.memory_store import CampaignMemoryError
    camp = fixture_n(tmp_path)
    if sabotage:
        sabotage(camp, monkeypatch)
    before = snapshot(camp.dir / "memory")

    if why is None:
        new_id = add(camp.dir, "place", name, other_names, summary)
        saved = store_of(camp.dir).entities[new_id]
        assert saved.name == name.strip()
        assert saved.aliases == (tuple(OTHERS) if other_names else ())
        assert saved.summary == summary.strip()
        return
    with pytest.raises(CampaignMemoryError if why == "memory_file_unusable" else EditError) as caught:
        add(camp.dir, "place", name, other_names, summary)

    assert caught.value.kind == why
    after = snapshot(camp.dir / "memory")
    if sabotage is no_write:
        # The shared atomic writer leaves its temporary file behind when the swap fails.
        after = {path: data for path, data in after.items() if not path.endswith(".tmp")}
    assert after == before
