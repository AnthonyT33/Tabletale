from pathlib import Path

import pytest
from memory_fakes import (FIRST_SESSION_BLOCK, FIRST_HOOK, NOW2, S, S2, SAVED_AT, alignment_table, assert_memory_error,
                          entity_ids, facts_of, ingest, make_camp, memory_dir, paste, read_entity,
                          read_hooks, read_log, write_entity)
from processing_fakes import snapshot

FIRST_NOTES = "NOTES Zoë"


@pytest.fixture
def camp(tmp_path):
    return make_camp(tmp_path)


def saved(camp):
    ingest(camp, camp.s, FIRST_SESSION_BLOCK, notes=FIRST_NOTES)
    return snapshot(camp.root)


def test_ingesting_a_session_paste_writes_entities_facts_links_hooks_the_paste_and_the_log(camp):
    raw = paste(FIRST_SESSION_BLOCK, FIRST_NOTES)
    result = ingest(camp, camp.s, raw)
    assert entity_ids(camp) == ["person-lord-vael", "person-thorin", "place-thornwick"]
    vael = read_entity(camp, "person-lord-vael")
    assert (vael["name"], vael["role"], vael["first_seen"], vael["aliases"]) == (
        "Lord Vael", "npc", S, ["the Baron"])
    assert vael["alignment"] == [{"value": "enemy", "session": S}]
    assert vael["link"] == [{"to": "place-thornwick", "relation": "rules", "session": S}]
    thorin = read_entity(camp, "person-thorin")
    assert (thorin["role"], thorin["player"], thorin["voice"]) == ("pc", "Dave", "")
    assert [(f["id"], f["known_by"]) for f in facts_of(camp, "person-lord-vael")] == [(f"{S}-f1", "party")]
    second = facts_of(camp, "place-thornwick")
    assert [(f["id"], f["known_by"], f["characters"], f["in_game"]) for f in second] == [
        (f"{S}-f2", "characters", ["person-thorin"], False)]
    assert read_hooks(camp) == [FIRST_HOOK]
    log = read_log(camp)
    assert (log["session"], log["saved_at"], log["summary"]) == (S, SAVED_AT, "Arrived.")
    assert log["created"] == ["person-lord-vael", "place-thornwick", "person-thorin"]
    assert log["facts"] == [f"{S}-f1", f"{S}-f2"] and log["hooks"] == [FIRST_HOOK["id"]]
    assert "rejected" not in log
    assert (memory_dir(camp) / "pastes" / f"{S}.md").read_bytes() == raw.encode("utf-8")
    assert result.unchanged is False and result.rejected == ()
    assert (list(result.created), list(result.updated), list(result.facts), list(result.hooks)) == (
        log["created"], [], log["facts"], log["hooks"])
    assert (camp.dir / "campaign_notes.md").read_bytes() == b"OLD\r\n"


@pytest.mark.parametrize("record, status, summary, alignment", [
    pytest.param({"name": "the baron", "aliases": ["Lord Vale"], "status": "dead", "summary": "Fell.",
                  "alignment": "enemy"}, "dead", "Fell.", [("enemy", S)], id="a-matched-by-an-alias"),
    pytest.param({"id": "person-lord-vael", "name": "Lord Vale", "alignment": "ally"}, "", "",
                 [("enemy", S), ("ally", S2)], id="b-matched-by-id-with-a-new-spelling"),
])
def test_a_later_paste_updates_the_matching_entity_without_renaming_or_resetting_it(
        camp, record, status, summary, alignment):
    saved(camp)
    result = ingest(camp, camp.s2, {"entities": [record]})
    assert entity_ids(camp) == ["person-lord-vael", "person-thorin", "place-thornwick"]
    vael = read_entity(camp, "person-lord-vael")
    assert (vael["name"], vael["aliases"], vael["first_seen"]) == ("Lord Vael", ["the Baron", "Lord Vale"], S)
    assert (vael["status"], vael["summary"]) == (status, summary)
    assert [(a["value"], a["session"]) for a in vael["alignment"]] == alignment
    assert [f["id"] for f in facts_of(camp, "person-lord-vael")] == [f"{S}-f1"]
    assert result.updated == ("person-lord-vael",) and result.created == ()


def test_an_alignment_is_refused_on_a_place_and_the_whole_record_is_skipped(camp):
    result = ingest(camp, camp.s, {"entities": [{"name": "Thornwick", "kind": "place", "alignment": "ally"}],
                                   "facts": [{"about": "Thornwick", "text": "A town."}]})
    assert [(section, reason) for section, reason, _ in result.rejected] == [
        ("entities", "invalid_record"), ("facts", "unknown_entity")]
    assert entity_ids(camp) == []


def test_an_alignment_value_outside_the_set_rejects_the_record(camp):
    result = ingest(camp, camp.s, {"entities": [{"name": "Rook", "kind": "person", "alignment": "friendly"}]})
    assert [(section, reason) for section, reason, _ in result.rejected] == [("entities", "invalid_record")]
    assert entity_ids(camp) == []


def test_alignment_is_compared_with_the_one_in_force_at_that_session_not_the_latest(camp):
    from core.memory_store import current_alignment, load_store
    write_entity(camp, "person-lord-vael", "person", "Lord Vael", first_seen=S2,
                 tables=alignment_table("enemy", S2))
    ingest(camp, camp.s, {"entities": [{"name": "Lord Vael", "alignment": "enemy"}]})
    history = sorted((a["session"], a["value"]) for a in read_entity(camp, "person-lord-vael")["alignment"])
    assert history == [(S, "enemy"), (S2, "enemy")]
    assert current_alignment(load_store(camp.dir).entities["person-lord-vael"]) == "enemy"


def delete_paste(camp):
    (memory_dir(camp) / "pastes" / f"{S}.md").unlink()


@pytest.mark.parametrize("newline", [pytest.param("\n", id="a-same-text"),
                                     pytest.param("\r\n", id="b-same-text-with-windows-newlines")])
def test_pasting_the_same_text_again_changes_nothing(camp, newline):
    saved(camp)
    before = snapshot(camp.root)
    result = ingest(camp, camp.s, paste(FIRST_SESSION_BLOCK, FIRST_NOTES).replace("\n", newline), now=NOW2)
    assert result.unchanged is True
    assert (result.created, result.updated, result.facts, result.hooks, result.rejected) == ((),) * 5
    assert snapshot(camp.root) == before
    assert read_log(camp)["saved_at"] == SAVED_AT


@pytest.mark.parametrize("raw, prepare", [
    pytest.param(paste(FIRST_SESSION_BLOCK, "OTHER NOTES"), None, id="c-a-different-text"),
    pytest.param(paste(FIRST_SESSION_BLOCK, FIRST_NOTES), delete_paste, id="d-the-kept-paste-is-gone"),
])
def test_a_second_paste_for_a_saved_session_is_refused_unless_it_is_the_same_text(camp, raw, prepare):
    saved(camp)
    if prepare:
        prepare(camp)
    before = snapshot(camp.root)
    with pytest.raises(ValueError) as caught:
        ingest(camp, camp.s, raw, now=NOW2)
    assert_memory_error(caught, "memory_session_saved")
    assert snapshot(camp.root) == before


def failing_write(path):
    return path.name == "hooks.toml"


def failing_log_write(path):
    return path.parent.name == "log"


@pytest.mark.parametrize("fails", [pytest.param(failing_write, id="a-hooks-file-write-fails"),
                                   pytest.param(failing_log_write, id="b-log-write-fails")])
def test_a_crash_before_the_log_leaves_the_session_unsaved_and_a_rerun_matches_a_clean_run(
        camp, tmp_path, monkeypatch, fails):
    import core.memory_ingest as module
    real = module.atomic_write_text

    def flaky(path, text):
        if fails(Path(path)):
            raise OSError("disk full")
        return real(path, text)

    monkeypatch.setattr(module, "atomic_write_text", flaky)
    with pytest.raises(OSError):
        ingest(camp, camp.s, FIRST_SESSION_BLOCK, notes=FIRST_NOTES)
    assert not (memory_dir(camp) / "log" / f"{S}.toml").exists()
    monkeypatch.setattr(module, "atomic_write_text", real)
    rerun = ingest(camp, camp.s, FIRST_SESSION_BLOCK, notes=FIRST_NOTES)
    clean = make_camp(tmp_path / "clean")
    clean_run = ingest(clean, clean.s, FIRST_SESSION_BLOCK, notes=FIRST_NOTES)
    assert rerun.unchanged is False
    assert rerun.rejected == ()
    assert rerun.facts == clean_run.facts == (f"{S}-f1", f"{S}-f2")
    for name in [*(f"entities/{i}.toml" for i in entity_ids(clean)), "hooks.toml", f"pastes/{S}.md"]:
        assert (memory_dir(camp) / name).read_bytes() == (memory_dir(clean) / name).read_bytes(), name
    assert entity_ids(camp) == entity_ids(clean)
    assert (memory_dir(camp) / "log" / f"{S}.toml").exists()


SECRET_NOTES = "NOTES SECRETWORD"
SECRET_OBJ = {**FIRST_SESSION_BLOCK, "facts": [{"about": "Lord Vael", "text": "SECRETWORD in a fact"}]}


def unusable_entity(camp):
    path = write_entity(camp, "place-x", "place", "X")
    path.write_text("[", encoding="utf-8")
    return path


@pytest.mark.parametrize("raw, kind, prepare", [
    pytest.param(paste(SECRET_OBJ, SECRET_NOTES), "memory_file_unusable", unusable_entity,
                 id="a-unusable-entity-file"),
    pytest.param(SECRET_NOTES + "\n", "memory_block_missing", None, id="b-no-memory-block"),
    pytest.param(SECRET_NOTES + "\n```\nBEGIN CAMPAIGN MEMORY 1\n{\nEND CAMPAIGN MEMORY\n```\n",
                 "memory_block_unreadable", None, id="c-unreadable-json-between-the-markers"),
])
def test_a_paste_that_cannot_be_used_is_refused_before_any_write_and_without_echoing_its_text(
        camp, raw, kind, prepare):
    bad = prepare(camp) if prepare else None
    before = snapshot(camp.root)
    with pytest.raises(ValueError) as caught:
        ingest(camp, camp.s, raw)
    assert_memory_error(caught, kind, bad)
    assert "SECRETWORD" not in str(caught.value)
    assert snapshot(camp.root) == before


LONE_SURROGATE_BLOCKS = [
    pytest.param({"entities": [{"name": "A\ud800", "kind": "person"}]}, id="a-in-a-record-that-would-be-stored"),
    pytest.param({"entities": [{"name": "Kept", "kind": "person"}, {"name": "B\ud800"}]},
                 id="b-only-in-a-record-that-would-be-rejected"),
    pytest.param({"entities": [{"name": "Kept", "kind": "person"}],
                  "facts": [{"about": "Nobody", "text": "t\udfff"}]}, id="c-in-a-fact-about-an-unknown-entity"),
]


@pytest.mark.parametrize("block", LONE_SURROGATE_BLOCKS)
def test_a_paste_with_a_lone_surrogate_escape_is_refused_before_any_write(camp, block):
    before = snapshot(camp.root)
    with pytest.raises(ValueError) as caught:
        ingest(camp, camp.s, block)
    assert_memory_error(caught, "memory_block_unreadable")
    assert snapshot(camp.root) == before
    assert not any(".tmp" in path for path in snapshot(camp.root))
    assert not memory_dir(camp).exists()


def test_a_session_folder_outside_this_campaigns_sessions_is_refused_before_anything_is_read(camp, tmp_path):
    from core.memory_store import CampaignMemoryError
    other = tmp_path / "data" / "Other" / "sessions" / "x"
    other.mkdir(parents=True)
    unusable_entity(camp)
    before = snapshot(camp.root)
    with pytest.raises(ValueError) as caught:
        ingest(camp, other, paste(SECRET_OBJ, SECRET_NOTES))
    assert not isinstance(caught.value, CampaignMemoryError)
    assert "SECRETWORD" not in str(caught.value)
    assert snapshot(camp.root) == before
