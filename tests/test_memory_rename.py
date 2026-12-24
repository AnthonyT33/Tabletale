"""Renaming an entry and changing its kind: what is written, what later AI notes do with it and what is refused."""
from dataclasses import replace

import pytest
from encyclopedia_fakes import loaded
from memory_edit_fakes import (MILL, NOW, PARTY, RANDY, JobSwitch, app_dir, fail_replacing, files_under,
                               store_of)
from memory_entry_fakes import (DEBT, HAND, MAP, OLDER, VARR, backups, changed_names, choose_tab, delete,
                                entry_file, fixture_v, linked_lines, memory_bytes, open_row, rename, varr)
from memory_fakes import S, S2, ingest, write_entity
from memory_select_fakes import align, break_memory, ent, write_store


def background_rows(tmp_path, campaign):
    from app.backgrounds_vm import BackgroundsViewModel
    return BackgroundsViewModel(campaign, app_dir=app_dir(tmp_path), busy=JobSwitch(),
                                now=lambda: NOW).state().rows


def older_folder(camp):
    folder = camp.dir / "sessions" / OLDER
    folder.mkdir()
    return folder


def test_a_rename_changes_only_the_name_and_keeps_the_old_one_as_another_name(tmp_path):
    camp = fixture_v(tmp_path)
    before = memory_bytes(camp.dir)
    original = before[f"entities/{VARR}.toml"]
    expected = original.replace(b'name = "Varr"', b'name = "Vahr"').replace(
        b'aliases = ["the Tinker"]', b'aliases = ["the Tinker", "Varr"]')
    assert expected.count(b"Vahr") == 1 and b'["the Tinker", "Varr"]' in expected

    rename(camp.dir, VARR, name=" Vahr\n")

    after = memory_bytes(camp.dir)
    assert changed_names(before, after) == {f"entities/{VARR}.toml"}
    assert after[f"entities/{VARR}.toml"] == expected
    (copy,) = backups(camp.dir)
    assert copy.name.endswith("-edit")
    assert files_under(copy) == before
    vm = loaded(camp.dir)
    open_row(vm, "Randy")
    assert [line for line in linked_lines(vm) if "Vahr" in line]
    assert not [line for line in linked_lines(vm) if "Varr" in line]


def same_text_in_another_case(tmp_path):
    camp = fixture_v(tmp_path)
    rename(camp.dir, VARR, name="VARR")
    saved = store_of(camp.dir).entities[VARR]
    assert (saved.name, saved.aliases) == ("VARR", ("the Tinker",))


def turned_off(tmp_path):
    camp = fixture_v(tmp_path)
    rename(camp.dir, VARR, name="Vahr", keep_old=False)
    saved = store_of(camp.dir).entities[VARR]
    assert (saved.name, saved.aliases) == ("Vahr", ("the Tinker",))


def new_name_was_an_other_name(tmp_path):
    camp = fixture_v(tmp_path)
    rename(camp.dir, HAND, name="The Hand")
    saved = store_of(camp.dir).entities[HAND]
    assert (saved.name, saved.aliases) == ("The Hand", ("Black Hand",))


def old_name_is_a_player_character(tmp_path):
    camp = fixture_v(tmp_path, extra=[ent("faction-ra", "Ra", first_seen=S)])
    rename(camp.dir, "faction-ra", name="Ra's Guard")
    assert store_of(camp.dir).entities["faction-ra"].aliases == ()

    from core.memory_edit import save_background
    save_background(camp.dir, "Ra", "Anthony", "Grew up in the mines.", "", NOW)
    result = ingest(camp, camp.s2, {"entities": [{"name": "Ra", "kind": "person", "status": "alive"}]}, PARTY)

    assert result.rejected == ()
    (ra,) = [e for e in store_of(camp.dir).entities.values() if e.name == "Ra"]
    assert (ra.kind, ra.role, ra.status, ra.background) == ("person", "pc", "alive", "Grew up in the mines.")


def old_name_is_someone_elses(tmp_path):
    camp = fixture_v(tmp_path, extra=[ent("faction-the-mill", "The Mill", first_seen=S)])
    rename(camp.dir, "faction-the-mill", name="Mill Guild")
    assert store_of(camp.dir).entities["faction-the-mill"].aliases == ()

    result = ingest(camp, camp.s2, {"entities": [{"name": "The Mill", "kind": "place", "status": "burnt"}]}, PARTY)

    assert result.rejected == ()
    assert store_of(camp.dir).entities[MILL].status == "burnt"


def a_player_characters_own_entry(tmp_path):
    camp = fixture_v(tmp_path)
    rename(camp.dir, RANDY, name="Randal", keep_old=False)
    saved = store_of(camp.dir).entities[RANDY]
    assert (saved.name, saved.aliases, saved.role, saved.player) == ("Randal", ("Randy",), "pc", "Nolan")
    assert [row for row in background_rows(tmp_path, camp.dir) if "Rand" in row] == ["Randy (Nolan)"]


def old_name_was_a_copied_list_line(tmp_path):
    copied = "Voss (also called: Old Voss)"
    camp = fixture_v(tmp_path, extra=[ent("person-voss", copied, first_seen=S)])
    rename(camp.dir, "person-voss", name="Voss")
    saved = store_of(camp.dir).entities["person-voss"]
    assert (saved.name, saved.aliases) == ("Voss", ())
    # the load drops copied other names, so only the file shows whether one was written
    assert b"also called" not in entry_file(camp.dir, "person-voss").read_bytes()

    result = ingest(camp, camp.s2, {"entities": [{"name": "Voss", "kind": "person", "status": "missing"}]}, PARTY)

    assert result.rejected == ()
    assert store_of(camp.dir).entities["person-voss"].status == "missing"


@pytest.mark.parametrize("case", [
    same_text_in_another_case, turned_off, new_name_was_an_other_name, old_name_is_a_player_character,
    old_name_is_someone_elses, a_player_characters_own_entry, old_name_was_a_copied_list_line])
def test_the_old_name_is_kept_only_when_it_is_safe_and_wanted(tmp_path, case):
    case(tmp_path)


def test_later_and_older_notes_that_use_the_old_name_find_the_renamed_entry(tmp_path):
    camp = fixture_v(tmp_path)
    rename(camp.dir, VARR, name="Vahr")

    later = ingest(camp, camp.s2, {
        "entities": [{"name": "Varr", "kind": "person", "summary": "A tinker on the run."}],
        "facts": [{"about": "Varr", "text": "Varr sold his cart.", "known_by": "party"}]}, PARTY)
    older = ingest(camp, older_folder(camp),
                   {"entities": [{"name": "Varr", "kind": "person", "status": "dead"}]}, PARTY)

    assert later.rejected == () == older.rejected
    saved = store_of(camp.dir).entities[VARR]
    assert (saved.name, saved.aliases.count("Varr")) == ("Vahr", 1)
    assert saved.summary == "A tinker on the run."
    assert "Varr sold his cart." in [f.text for f in saved.facts]
    assert saved.status == "hiding"


def test_an_entry_renamed_to_a_player_characters_name_becomes_that_character(tmp_path):
    camp = fixture_v(tmp_path)

    rename(camp.dir, VARR, name="Ra")

    saved = store_of(camp.dir).entities[VARR]
    assert (saved.name, saved.role, saved.player) == ("Ra", "pc", "Anthony")
    assert [row for row in background_rows(tmp_path, camp.dir) if row.startswith("Ra (")] == ["Ra (Anthony)"]


def change_kind(tmp_path, entity_id, kind, extra=()):
    """Changes one entry's kind, checks all that must survive it, and returns the campaign and the saved entry."""
    camp = fixture_v(tmp_path, extra=extra)
    old = store_of(camp.dir).entities[entity_id]
    before = memory_bytes(camp.dir)

    rename(camp.dir, entity_id, kind=kind)

    assert changed_names(before, memory_bytes(camp.dir)) == {f"entities/{entity_id}.toml"}
    saved = store_of(camp.dir).entities[entity_id]
    assert (saved.id, saved.kind, saved.kind_by_hand) == (entity_id, kind, True)
    assert b"kind_by_hand = true" in entry_file(camp.dir, entity_id).read_bytes()
    for field in ("name", "aliases", "first_seen", "status", "summary", "facts", "links"):
        assert getattr(saved, field) == getattr(old, field), field
    return camp, saved


def person_to_place(tmp_path):
    camp, saved = change_kind(tmp_path, VARR, "place")
    assert (saved.role, saved.player, saved.voice, saved.alignment) == ("", "", "", ())
    vm = loaded(camp.dir)
    choose_tab(vm, "Places")
    assert [text for text in vm.state().entries if text.startswith("Varr")]
    choose_tab(vm, "All")
    for row in ("Randy", DEBT, MAP):
        open_row(vm, row)
        assert [line for line in linked_lines(vm) if "Varr" in line], row


def faction_to_person(tmp_path):
    _camp, saved = change_kind(tmp_path, HAND, "person")
    assert (saved.role, saved.alignment) == ("npc", align(("ally", S)))


def faction_with_a_characters_name_to_person(tmp_path):
    _camp, saved = change_kind(tmp_path, "faction-ra", "person", extra=[ent("faction-ra", "Ra", first_seen=S)])
    assert (saved.role, saved.player) == ("pc", "Anthony")


def place_to_item(tmp_path):
    change_kind(tmp_path, MILL, "item")


def place_to_plot_thread(tmp_path):
    change_kind(tmp_path, MILL, "thread")


@pytest.mark.parametrize("case", [person_to_place, faction_to_person, faction_with_a_characters_name_to_person,
                                  place_to_item, place_to_plot_thread])
def test_a_change_of_kind_keeps_the_file_and_drops_only_what_the_new_kind_cannot_hold(tmp_path, case):
    case(tmp_path)


def test_later_notes_cannot_change_back_a_kind_set_by_hand(tmp_path):
    camp = fixture_v(tmp_path / "place")
    rename(camp.dir, VARR, kind="place")
    ids = set(store_of(camp.dir).entities)

    result = ingest(camp, camp.s2, {"entities": [
        {"name": "Varr", "kind": "person", "alignment": "enemy", "status": "gone", "aliases": ["Varro"],
         "kind_by_hand": False}]}, PARTY)

    assert result.rejected == ()
    assert set(store_of(camp.dir).entities) == ids
    saved = store_of(camp.dir).entities[VARR]
    assert (saved.kind, saved.alignment, saved.status, saved.kind_by_hand) == ("place", (), "gone", True)
    assert "Varro" in saved.aliases

    camp = fixture_v(tmp_path / "person")
    rename(camp.dir, HAND, kind="person")

    result = ingest(camp, camp.s2, {"entities": [{"name": "Black Hand", "kind": "faction", "alignment": "enemy"}]},
                    PARTY)

    assert result.rejected == ()
    saved = store_of(camp.dir).entities[HAND]
    assert (saved.kind, saved.alignment) == ("person", align(("ally", S), ("enemy", S2)))


@pytest.mark.parametrize("entity_id, good, bad", [
    pytest.param("place-x", "kind_by_hand = true\n", 'kind_by_hand = "yes"\n', id="kind-mark-not-boolean"),
    pytest.param("place-x", "deleted = false\n", "deleted = 1\n", id="deleted-not-boolean"),
    pytest.param("hook-x", None, "kind_by_hand = true\n", id="id-of-no-kind"),
])
def test_the_new_keys_load_only_with_true_or_false_on_an_id_of_one_of_the_kinds(tmp_path, entity_id, good, bad):
    from core.memory_store import CampaignMemoryError, load_store
    camp = fixture_v(tmp_path)
    if good is None:
        control = write_entity(camp, "person-y", "place", "Y")
        good = "kind_by_hand = true\n"
    else:
        control = write_entity(camp, entity_id, "place", "Y")
    control.write_bytes(control.read_bytes() + good.encode())
    assert load_store(camp.dir).entities[control.stem].kind == "place"
    control.unlink()
    path = write_entity(camp, entity_id, "place", "X")
    path.write_bytes(path.read_bytes() + bad.encode())

    with pytest.raises(CampaignMemoryError) as caught:
        load_store(camp.dir)

    assert (caught.value.kind, caught.value.path) == ("memory_file_unusable", path)


@pytest.mark.parametrize("keep, drop", [(VARR, HAND), (HAND, VARR)])
def test_a_new_kind_and_name_go_in_one_write_and_the_entry_can_then_be_merged(tmp_path, keep, drop):
    from core.memory_merge import merge_entries
    camp = fixture_v(tmp_path)
    before = memory_bytes(camp.dir)

    rename(camp.dir, VARR, name="Vahr", kind="faction")

    assert changed_names(before, memory_bytes(camp.dir)) == {f"entities/{VARR}.toml"}
    merge_entries(camp.dir, keep, drop, NOW)

    entities = store_of(camp.dir).entities
    assert drop not in entities
    assert entities[keep].kind == "faction"
    assert {"He mends kettles.", "He limps."} <= {f.text for f in entities[keep].facts}


def with_background(camp, patch):
    write_store(camp.dir, [varr(background="Born on a barge.")])


def renamed_on_disk(camp, patch):
    write_store(camp.dir, [replace(varr(), name="Varro")])


def gone(camp, patch):
    entry_file(camp.dir, VARR).unlink()


def already_deleted(camp, patch):
    delete(camp.dir, VARR)


def failed_copy(camp, patch):
    (camp.dir / "memory_backups").write_bytes(b"a file where the copies go")


def failed_write(camp, patch):
    fail_replacing(patch, lambda path: path.parent.name == "entities")


def linked_file(camp, patch):
    target = camp.root / "elsewhere.toml"
    entry_file(camp.dir, VARR).rename(target)
    entry_file(camp.dir, VARR).symlink_to(target)


def damaged(camp, patch):
    break_memory(camp.dir)


@pytest.mark.parametrize("entity_id, change, why, names, sabotage", [
    pytest.param(VARR, {"name": "   "}, "blank", None, None, id="blank"),
    pytest.param(VARR, {"name": "n" * 101}, "too_long", None, None, id="name-101"),
    pytest.param(VARR, {"name": "the  MILL"}, "exists", MILL, None, id="taken-case-and-spacing"),
    pytest.param(VARR, {"name": "The Hand"}, "exists", HAND, None, id="taken-other-name"),
    pytest.param(VARR, {"name": "The Mill (also called: Old Mill)"}, "exists", MILL, None, id="taken-copied-form"),
    pytest.param(MILL, {"name": "Ra"}, "player_character", None, None, id="character-name-on-a-place"),
    pytest.param(VARR, {"name": "Ra", "kind": "place"}, "player_character", None, None, id="name-and-kind"),
    pytest.param(RANDY, {"kind": "place"}, "player_character", None, None, id="character-stops-being-a-person"),
    pytest.param(VARR, {"kind": "faction"}, "has_background", None, with_background, id="background"),
    pytest.param(VARR, {"name": "Vahr"}, "changed", None, renamed_on_disk, id="renamed-on-disk"),
    pytest.param(VARR, {"name": "Vahr"}, "changed", None, gone, id="gone"),
    pytest.param(VARR, {"name": "Vahr"}, "changed", None, already_deleted, id="already-deleted"),
    pytest.param(VARR, {"name": "Vahr"}, "not_saved", None, failed_copy, id="failed-copy"),
    pytest.param(VARR, {"name": "Vahr"}, "not_saved", None, failed_write, id="failed-write"),
    pytest.param(VARR, {"name": "Vahr"}, "not_saved", None, linked_file, id="link-at-the-path"),
    pytest.param(VARR, {"name": "Vahr"}, "memory_file_unusable", None, damaged, id="damaged-memory"),
    pytest.param(VARR, {"kind": "place"}, None, None, None, id="long-name-left-alone"),
])
def test_a_refused_rename_or_change_of_kind_says_why_and_writes_nothing(
        tmp_path, monkeypatch, entity_id, change, why, names, sabotage):
    from core.memory_edit import EditError
    from core.memory_store import CampaignMemoryError
    camp = fixture_v(tmp_path)
    if why is None:
        write_store(camp.dir, [replace(varr(), name="n" * 120)])
    shown = store_of(camp.dir).entities[entity_id]
    if sabotage:
        sabotage(camp, monkeypatch)
    before = memory_bytes(camp.dir)

    if why is None:
        rename(camp.dir, entity_id, shown=shown, **change)
        saved = store_of(camp.dir).entities[entity_id]
        assert (saved.kind, saved.name) == ("place", "n" * 120)
        return
    with pytest.raises(CampaignMemoryError if why == "memory_file_unusable" else EditError) as caught:
        rename(camp.dir, entity_id, shown=shown, **change)

    assert caught.value.kind == why
    if names:
        assert caught.value.entry_id == names
    after = memory_bytes(camp.dir)
    if sabotage is failed_write:
        # The shared atomic writer leaves its temporary file behind when the swap fails.
        after = {path: data for path, data in after.items() if not path.endswith(".tmp")}
    assert after == before
