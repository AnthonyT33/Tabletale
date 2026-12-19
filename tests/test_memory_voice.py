from dataclasses import replace

import pytest
from memory_fakes import assert_memory_error
from processing_fakes import snapshot
from voice_fakes import (GRIMBLE_VOICE, break_store, char_row, entity_bytes, grimble_row, mv_camp,
                         voice_of)

from core.memory_store import CampaignMemoryError, entity_toml, load_store


def changed(before, after):
    return {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}


def test_a_confirmed_character_voice_is_written_to_its_person_once_and_a_repeat_writes_nothing(
        tmp_path, monkeypatch):
    from core import memory_voice
    camp = mv_camp(tmp_path)
    entities = load_store(camp).entities
    before = snapshot(tmp_path)
    rows = {"L0": grimble_row(), "L1": char_row("Dave", "Thorin", "person-thorin")}

    assert memory_voice.link_character_voices(camp, rows) == ("person-grimble", "person-thorin")

    assert entity_bytes(camp, "person-grimble") == entity_toml(
        replace(entities["person-grimble"], voice=GRIMBLE_VOICE)).encode("utf-8")
    assert entity_bytes(camp, "person-thorin") == entity_toml(
        replace(entities["person-thorin"], voice="Dave as Thorin")).encode("utf-8")
    memory = "data/Camp/memory/entities/"
    assert changed(before, snapshot(tmp_path)) == {memory + "person-grimble.toml",
                                                   memory + "person-thorin.toml"}

    writes = []
    real = memory_voice.atomic_write_text

    def recording(path, text):
        writes.append(path)
        real(path, text)
    monkeypatch.setattr(memory_voice, "atomic_write_text", recording)
    settled = snapshot(tmp_path)
    assert memory_voice.link_character_voices(camp, rows) == ()
    assert writes == []
    assert snapshot(tmp_path) == settled


def row_for(entity_id, name="Dave", character="Grimble"):
    return char_row(name, character, entity_id)


SKIPPED = [
    pytest.param({"L0": row_for("person-nobody")}, id="a-no-such-entity"),
    pytest.param({"L0": row_for("place-thornwick")}, id="b-not-a-person"),
    pytest.param({"L0": row_for("person-mira", "Dave", "Mira")}, id="c-another-players-character"),
    pytest.param({"L0": grimble_row(), "L1": row_for("person-grimble", "Ann")}, id="d-two-keys-one-entity"),
    pytest.param({"L0": row_for("../../evil")}, id="e-an-id-is-never-a-path"),
    pytest.param({"L0": row_for(7)}, id="f-a-non-text-id"),
    pytest.param({"L0": char_row("Dave", None, "person-grimble")}, id="g-no-character"),
    pytest.param({"L0": row_for("person-grimble", "-")}, id="h-a-dropped-player"),
]


@pytest.mark.parametrize("rows", SKIPPED)
def test_a_row_that_cannot_be_linked_leaves_every_file_untouched(tmp_path, rows):
    from core.memory_voice import link_character_voices
    camp = mv_camp(tmp_path)
    before = snapshot(tmp_path)

    assert link_character_voices(camp, rows) == ()

    assert snapshot(tmp_path) == before


def test_a_newer_character_voice_replaces_the_link_and_a_run_that_omits_the_person_keeps_it(tmp_path):
    from core.memory_voice import link_character_voices
    camp = mv_camp(tmp_path)
    assert voice_of(camp, "person-zook") == "Ann as Zook"

    assert link_character_voices(camp, {"L0": row_for("person-zook", "Dave", "Zook")}) == ("person-zook",)
    assert voice_of(camp, "person-zook") == "Dave as Zook"

    assert link_character_voices(camp, {"L0": grimble_row(), "L1": char_row("Ann")}) == ("person-grimble",)
    assert voice_of(camp, "person-zook") == "Dave as Zook"


PLAIN_ROWS = {"L0": char_row("Dave"), "L1": char_row("Ann")}
EMPTY_ID_ROWS = {"L0": char_row("Dave", "Grimble", "")}
VL1_ROWS = {"L0": grimble_row(), "L1": char_row("Dave", "Thorin", "person-thorin")}


@pytest.mark.parametrize("broken, rows, raises", [
    pytest.param(True, PLAIN_ROWS, False, id="a-plain-rows-never-read-a-broken-store"),
    pytest.param(True, EMPTY_ID_ROWS, False, id="d-an-empty-character-id-never-reads-a-broken-store"),
    pytest.param(True, VL1_ROWS, True, id="b-a-broken-store-raises-its-error-and-nothing-is-written"),
    pytest.param(False, VL1_ROWS, False, id="c-no-memory-folder-links-nothing-and-creates-none"),
])
def test_the_store_is_read_only_when_a_character_row_names_an_entity_and_no_folder_is_created(
        tmp_path, broken, rows, raises):
    from core.memory_voice import link_character_voices
    camp = tmp_path / "data" / "Camp"
    camp.mkdir(parents=True)
    bad = break_store(camp) if broken else None
    before = snapshot(tmp_path)

    if raises:
        with pytest.raises(CampaignMemoryError) as caught:
            link_character_voices(camp, rows)
        assert_memory_error(caught, "memory_file_unusable", bad)
    else:
        assert link_character_voices(camp, rows) == ()

    assert snapshot(tmp_path) == before
    assert (camp / "memory").exists() is broken
