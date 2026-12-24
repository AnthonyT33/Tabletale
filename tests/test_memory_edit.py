"""The file keys for backgrounds and hand-written facts, and the owner's changes to them."""
import tomllib
from dataclasses import replace
from datetime import datetime

import pytest
from memory_edit_fakes import (A, B, C, NOW, RANDY, app_dir, entry, fact_of, fact_texts, fail_replacing,
                               files_under, fixture_h, randy)
from memory_fakes import S, assert_memory_error, ingest, make_camp
from memory_map_fakes import lnk
from memory_select_fakes import align, break_memory, ent, fct, write_store
from storage_fakes import directory_link_or_skip, snapshot, symlink_or_skip

PLAIN_TEXT = ('id = "person-x"\nkind = "person"\nname = "X"\naliases = []\nrole = "npc"\n'
              'player = ""\nvoice = ""\nfirst_seen = ""\nstatus = ""\nsummary = ""\n\n'
              f'[[fact]]\nid = "f1"\ntext = "t"\nsession = "{S}"\nin_game = true\n'
              'known_by = "dm"\ncharacters = []\ncontradicts = ""\n')
TWO_PARAGRAPHS = 'He said "go".\n\nThen he left.'


def test_the_new_keys_are_written_only_when_used_in_their_places_and_load_back_equal(tmp_path):
    from core.memory_store import entity_toml, load_store
    plain = ent("person-x", "X", facts=(fct("f1", "t", S),))
    assert entity_toml(replace(plain, background="  ", removed_facts=())) == PLAIN_TEXT
    full = ent("person-y", "Y", background=TWO_PARAGRAPHS, removed_facts=('An "old" line.', "Another."),
               alignment=align(("ally", S)),
               facts=(fct("hand-1", "t", "", by_hand=True), fct("f2", "u", S)))
    place = ent("place-z", "Z", removed_facts=("Gone.",))

    text = entity_toml(full)

    lines = text.splitlines()
    summary = next(i for i, line in enumerate(lines) if line.startswith("summary = "))
    assert lines[summary + 1].startswith("background = ")
    assert lines[summary + 2].startswith("removed_facts = ")
    assert lines[summary + 3:summary + 5] == ["", "[[alignment]]"]
    first, second = text.split("[[fact]]\n")[1:]
    assert first.strip().splitlines()[-1] == "by_hand = true"
    assert "by_hand" not in second
    assert tomllib.loads(text)["background"] == TWO_PARAGRAPHS
    campaign = write_store(tmp_path / "Camp", [full, place])
    assert load_store(campaign).entities == {full.id: full, place.id: place}


def person_file(extra="", fact_extra=""):
    return (f'id = "person-x"\nkind = "person"\nname = "X"\n{extra}\n[[fact]]\nid = "f1"\n'
            f'text = "t"\nsession = "{S}"\n{fact_extra}')


GOOD_BACKGROUND = person_file('background = "b"\n')
BAD_KEYS = [
    pytest.param("person-x", GOOD_BACKGROUND, "place-x",
                 'id = "place-x"\nkind = "place"\nname = "X"\nbackground = "b"\n', id="background-on-a-place"),
    pytest.param("person-x", GOOD_BACKGROUND, "person-x", person_file("background = 3\n"),
                 id="background-not-text"),
    pytest.param("person-x", person_file('removed_facts = ["x"]\n'), "person-x",
                 person_file('removed_facts = "x"\n'), id="removed-facts-not-a-list"),
    pytest.param("person-x", person_file(fact_extra="by_hand = true\n"), "person-x",
                 person_file(fact_extra='by_hand = "yes"\n'), id="by-hand-not-a-boolean"),
]


@pytest.mark.parametrize("good_id, good, bad_id, bad", BAD_KEYS)
def test_a_new_key_in_the_wrong_place_or_form_makes_the_file_unusable(tmp_path, good_id, good, bad_id, bad):
    from core.memory_store import load_store
    folder = tmp_path / "Camp" / "memory" / "entities"
    folder.mkdir(parents=True)
    (folder / f"{good_id}.toml").write_text(good, encoding="utf-8")
    assert list(load_store(tmp_path / "Camp").entities) == [good_id]
    path = folder / f"{bad_id}.toml"
    path.write_text(bad, encoding="utf-8")

    with pytest.raises(ValueError) as caught:
        load_store(tmp_path / "Camp")

    assert_memory_error(caught, "memory_file_unusable", path)


def test_added_facts_go_last_with_hand_ids_and_no_other_file_changes(tmp_path):
    from core.memory_edit import add_fact, delete_fact
    from core.memory_store import Fact
    camp = fixture_h(tmp_path)
    memory = camp.dir / "memory"
    before = files_under(memory)
    old = entry(camp.dir).facts
    longest = "x" * 300

    add_fact(camp.dir, RANDY, longest, "dm", NOW)
    add_fact(camp.dir, RANDY, "Randy fears\r\nthe \ud800water.", "party", NOW)

    assert entry(camp.dir).facts == old + (
        Fact(id="hand-1", text=longest, session="", in_game=True, known_by="dm", by_hand=True),
        Fact(id="hand-2", text="Randy fears the \ufffdwater.", session="", in_game=True, known_by="party",
             by_hand=True))
    after = files_under(memory)
    changed = f"entities/{RANDY}.toml"
    assert {k: v for k, v in after.items() if k != changed} == {k: v for k, v in before.items() if k != changed}

    delete_fact(camp.dir, RANDY, fact_of(camp.dir, longest), NOW)
    add_fact(camp.dir, RANDY, "Randy sings.", "dm", NOW)

    assert [f.id for f in entry(camp.dir).facts[-2:]] == ["hand-2", "hand-1"]


HORSE = "Randy owes Grak a horse."
CHANGES = [
    pytest.param(HORSE, "Randy owes Grak a boat.", "dm", (), (HORSE,), id="new-text"),
    pytest.param(HORSE, "RANDY owes grak a HORSE.", "characters", ("person-grak",), (),
                 id="only-case"),
    pytest.param(HORSE, HORSE, "party", (), (), id="only-who-knows-it"),
    pytest.param(HORSE, "Randy owes Grak a mule.", "characters", ("person-grak",), (HORSE,),
                 id="new-text-same-who"),
    pytest.param("y" * 400, "y" * 400, "party", (), (), id="untouched-text-over-the-limit"),
]


@pytest.mark.parametrize("old_text, new_text, known_by, characters, removed", CHANGES)
def test_a_changed_fact_keeps_its_place_and_only_what_the_owner_changed_differs(
        tmp_path, old_text, new_text, known_by, characters, removed):
    from core.memory_edit import change_fact
    old = fct(f"{S}-f2", old_text, S, in_game=False, known_by="characters", characters=("person-grak",),
              contradicts="He owns no horse.")
    first, last = fct(f"{S}-f1", A, S), fct(f"{S}-f3", C, S)
    camp = fixture_h(tmp_path, extra=[ent("person-grak", "Grak")],
                     randy_entry=randy(facts=(first, old, last)))

    change_fact(camp.dir, RANDY, fact_of(camp.dir, old_text), new_text, known_by, NOW)

    saved = entry(camp.dir)
    assert saved.facts == (
        first, replace(old, text=new_text, known_by=known_by, characters=characters, by_hand=True), last)
    assert saved.removed_facts == removed


def test_a_deleted_or_replaced_wording_is_remembered_until_the_owner_writes_it_again(tmp_path):
    from core.memory_edit import add_fact, change_fact, delete_fact
    camp = fixture_h(tmp_path)

    delete_fact(camp.dir, RANDY, fact_of(camp.dir, B), NOW)

    assert fact_texts(camp.dir) == [A, C]
    assert entry(camp.dir).removed_facts == (B,)

    add_fact(camp.dir, RANDY, "randy grew up by the SEA.", "dm", NOW)

    assert fact_texts(camp.dir) == [A, C, "randy grew up by the SEA."]
    assert entry(camp.dir).removed_facts == ()

    delete_fact(camp.dir, RANDY, fact_of(camp.dir, C), NOW)
    change_fact(camp.dir, RANDY, fact_of(camp.dir, A), C, "dm", NOW)

    assert entry(camp.dir).removed_facts == (A,)


def blank_fact(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    return lambda: add_fact(camp.dir, RANDY, "  \r\n ", "dm", NOW)


def too_long_fact(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    return lambda: add_fact(camp.dir, RANDY, "x" * 301, "dm", NOW)


def same_as_another_fact(camp, tmp_path, monkeypatch):
    from core.memory_edit import change_fact
    shown = fact_of(camp.dir, B)
    return lambda: change_fact(camp.dir, RANDY, shown, "randy OWES vael gold.", "dm", NOW)


def entry_gone(camp, tmp_path, monkeypatch):
    from core.memory_edit import change_fact
    shown = fact_of(camp.dir, A)
    (camp.dir / "memory" / "entities" / f"{RANDY}.toml").unlink()
    return lambda: change_fact(camp.dir, RANDY, shown, "New.", "dm", NOW)


def fact_changed_on_disk(camp, tmp_path, monkeypatch):
    from core.memory_edit import delete_fact
    shown = fact_of(camp.dir, A)
    write_store(camp.dir, [randy(facts=(fct(f"{S}-f1", "Randy paid Vael.", S),))])
    return lambda: delete_fact(camp.dir, RANDY, shown, NOW)


def background_changed_on_disk(camp, tmp_path, monkeypatch):
    from core.memory_edit import save_background
    write_store(camp.dir, [randy(background="Written meanwhile.")])
    return lambda: save_background(camp.dir, "Randy", "Nolan", "Mine.", "", NOW)


def damaged_store(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    break_memory(camp.dir)
    return lambda: add_fact(camp.dir, RANDY, "New.", "dm", NOW)


def linked_entry_file(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    path = camp.dir / "memory" / "entities" / f"{RANDY}.toml"
    path.rename(tmp_path / "outside" / "randy.toml")
    symlink_or_skip(path, tmp_path / "outside" / "randy.toml")
    return lambda: add_fact(camp.dir, RANDY, "New.", "dm", NOW)


def linked_memory_folder(camp, tmp_path, monkeypatch):
    from core.memory_edit import save_background
    (camp.dir / "memory").rename(tmp_path / "outside" / "memory")
    directory_link_or_skip(camp.dir / "memory", tmp_path / "outside" / "memory")
    return lambda: save_background(camp.dir, "Ra", "Anthony", "Mines.", "", NOW)


def failed_copy(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    (camp.dir / "memory_backups").write_bytes(b"a file where the copies go")
    return lambda: add_fact(camp.dir, RANDY, "New.", "dm", NOW)


def failed_write(camp, tmp_path, monkeypatch):
    from core.memory_edit import add_fact
    fail_replacing(monkeypatch, lambda path: path.name == f"{RANDY}.toml")
    return lambda: add_fact(camp.dir, RANDY, "New.", "dm", NOW)


REFUSALS = [
    pytest.param(blank_fact, "blank", id="blank"),
    pytest.param(too_long_fact, "too_long", id="301-characters"),
    pytest.param(same_as_another_fact, "duplicate_fact", id="another-facts-text"),
    pytest.param(entry_gone, "changed", id="entry-gone"),
    pytest.param(fact_changed_on_disk, "changed", id="fact-changed-on-disk"),
    pytest.param(background_changed_on_disk, "changed", id="background-changed-on-disk"),
    pytest.param(damaged_store, "memory_file_unusable", id="damaged-store"),
    pytest.param(linked_entry_file, "not_saved", id="a-link-at-the-path"),
    pytest.param(linked_memory_folder, "not_saved", id="a-linked-folder"),
    pytest.param(failed_copy, "not_saved", id="failed-copy"),
    pytest.param(failed_write, "not_saved", id="failed-write"),
]


@pytest.mark.parametrize("prepare, kind", REFUSALS)
def test_a_refused_change_says_why_and_changes_nothing(tmp_path, monkeypatch, prepare, kind):
    from core.memory_edit import EditError
    from core.memory_store import CampaignMemoryError
    camp = fixture_h(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    act = prepare(camp, tmp_path, monkeypatch)
    before, outside_before = snapshot(camp.dir / "memory"), snapshot(outside)

    with pytest.raises(CampaignMemoryError if kind == "memory_file_unusable" else EditError) as caught:
        act()

    assert caught.value.kind == kind
    after = snapshot(camp.dir / "memory")
    if prepare is failed_write:
        # The shared atomic writer leaves its temporary file behind when the swap fails.
        after = {name: data for name, data in after.items() if not name.endswith(".tmp")}
    assert after == before
    assert snapshot(outside) == outside_before


def test_the_first_change_of_each_day_copies_the_memory_and_later_ones_do_not(tmp_path):
    from core.memory_edit import add_fact
    camp = fixture_h(tmp_path)
    memory, backups = camp.dir / "memory", camp.dir / "memory_backups"
    (backups / "2026-12-23_080000-merge").mkdir(parents=True)
    first_day = files_under(memory)

    add_fact(camp.dir, RANDY, "One.", "dm", datetime(2026, 12, 23, 10, 0, 0))
    add_fact(camp.dir, RANDY, "Two.", "dm", datetime(2026, 12, 23, 23, 59, 59))
    second_day = files_under(memory)
    add_fact(camp.dir, RANDY, "Three.", "dm", datetime(2026, 12, 24, 0, 0, 30))

    copies = sorted(p.name for p in backups.iterdir() if p.name.endswith("-edit"))
    assert copies == ["2026-12-23_100000-edit", "2026-12-24_000030-edit"]
    assert [files_under(backups / name) for name in copies] == [first_day, second_day]


def test_saving_a_background_changes_only_that_key_and_clearing_it_removes_the_key(tmp_path):
    from core.memory_edit import save_background
    camp = make_camp(tmp_path)
    npc = ent("person-old-rahim", "Old Rahim", aliases=("Ra",), voice="Anthony as Ra", first_seen=S,
              facts=(fct(f"{S}-f1", "He sells rope.", S),), links=(lnk("place-mill", "owns", S),))
    write_store(camp.dir, [npc, ent("place-mill", "The Mill")])
    path = camp.dir / "memory" / "entities" / "person-old-rahim.toml"
    old = path.read_bytes()

    save_background(camp.dir, "Ra", "Anthony", "Grew up in the mines.", "", NOW)

    assert entry(camp.dir, npc.id) == replace(npc, background="Grew up in the mines.")
    assert b"".join(line for line in path.read_bytes().splitlines(True)
                    if not line.startswith(b"background = ")) == old

    save_background(camp.dir, "Ra", "Anthony", "  \n ", "Grew up in the mines.", NOW)

    assert path.read_bytes() == old

    ingest(camp, camp.s2, {"entities": [{"name": "Ra", "kind": "person", "status": "alive"}]})

    assert entry(camp.dir, npc.id).status == "alive"
    assert b"background" not in path.read_bytes()
    assert sorted(p.stem for p in path.parent.glob("*.toml")) == ["person-old-rahim", "place-mill"]


def test_a_first_background_creates_the_characters_one_entry_that_later_sessions_use(tmp_path):
    from core.memory_edit import save_background
    from core.memory_store import Entity
    camp = make_camp(tmp_path)

    save_background(camp.dir, "Ra", "Anthony", "Mines.", "", NOW)

    assert entry(camp.dir, "person-ra") == Entity(id="person-ra", kind="person", name="Ra", role="pc",
                                                  player="Anthony", first_seen="", background="Mines.")
    assert not list((camp.dir / "memory_backups").glob("*"))

    save_background(camp.dir, "Ra", "Anthony", "Salt mines.", "Mines.", NOW)
    ingest(camp, camp.s2, {"entities": [{"name": "Ra", "kind": "person", "status": "alive"}]})

    assert sorted(p.stem for p in (camp.dir / "memory" / "entities").glob("*.toml")) == ["person-ra"]
    ra = entry(camp.dir, "person-ra")
    assert (ra.background, ra.status, ra.first_seen) == ("Salt mines.", "alive", "")


def test_pasted_text_is_saved_clean_with_its_paragraphs_up_to_2000_characters(tmp_path):
    from core.memory_edit import EditError, save_background
    camp = fixture_h(tmp_path)
    app_dir(tmp_path)

    save_background(camp.dir, "Randy", "Nolan",
                    "\r\n\r\n  First\x00 line.\r\n\r\nSecond \ud800 line.  \r\n\r\n", "", NOW)

    cleaned = "First\ufffd line.\n\nSecond \ufffd line."
    assert entry(camp.dir).background == cleaned

    save_background(camp.dir, "Randy", "Nolan", "\r\n" + "x" * 1000 + "\r\n" + "y" * 999 + "  \r\n",
                    cleaned, NOW)

    longest = "x" * 1000 + "\n" + "y" * 999
    assert entry(camp.dir).background == longest
    with pytest.raises(EditError) as caught:
        save_background(camp.dir, "Randy", "Nolan", "z" * 2001, longest, NOW)
    assert caught.value.kind == "too_long"
    assert entry(camp.dir).background == longest
