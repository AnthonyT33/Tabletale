"""Saving a session never overwrites what a later session said, whatever order sessions are saved in."""
import json
from datetime import datetime

import pytest
from ai_pass_helpers import FakeComplete, block, entity, fact, reply, run_pass, session_rows, write_transcript
from encyclopedia_fakes import log_path
from memory_edit_fakes import fail_replacing, files_under
from memory_fakes import (alignment_table, assert_memory_error, ingest, make_camp, memory_dir, paste,
                          read_entity, read_hooks, read_log, write_entity)
from memory_select_fakes import ent, hk, write_store
from processing_fakes import snapshot

OLD, MID, NEW = "2025-09-18_1900", "2025-09-25_1900", "2025-10-02_1900"
NOW = datetime(2025, 10, 20, 12, 0, 0)
PARTY = {"Nolan": "Randy", "Quinn": "Dungeon Master"}
VAEL, RANDY, MILL, THORN = "person-lord-vael", "person-randy", "place-mill", "place-thornwick"
NAMES = {VAEL: ("Lord Vael", "person"), RANDY: ("Randy", "person"), MILL: ("The Mill", "place"),
         THORN: ("Thornwick", "place")}


def log_literal(session, created=(), updated=()):
    """A session log as v0.1.5 wrote it."""
    return (f'session = "{session}"\nsaved_at = "2025-10-03T10:00:00"\nin_world_date = ""\nsummary = ""\n'
            f"created = {json.dumps(list(created))}\nupdated = {json.dumps(list(updated))}\n"
            "facts = []\nhooks = []\n")


def stored(camp, session, records, created=(), updated=()):
    """A session that is already saved: its folder, its own text and its log."""
    (camp.dir / "sessions" / session).mkdir(parents=True, exist_ok=True)
    pastes = memory_dir(camp) / "pastes"
    pastes.mkdir(parents=True, exist_ok=True)
    (pastes / f"{session}.md").write_bytes(paste({"entities": records}).encode("utf-8"))
    path = log_path(camp.dir, session)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(log_literal(session, created, updated).encode("utf-8"))


def record(entity_id, status="", summary="", **more):
    name, kind = NAMES[entity_id]
    return {"name": name, "kind": kind, "status": status, "summary": summary, **more}


def folder_of(camp, session):
    folder = camp.dir / "sessions" / session
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save(camp, session, obj, now=NOW):
    return ingest(camp, folder_of(camp, session), obj, party=PARTY, now=now)


def texts_of(camp, entity_id):
    data = read_entity(camp, entity_id)
    return data["status"], data["summary"]


def alignment_of(camp, entity_id):
    return [(row["value"], row["session"]) for row in read_entity(camp, entity_id).get("alignment", [])]


def current(camp, entity_id):
    from core.memory_store import current_alignment, load_store
    return current_alignment(load_store(camp.dir).entities[entity_id])


def mill_fact():
    return (f'\n[[fact]]\nid = "{NEW}-f1"\ntext = "The wheel broke."\nsession = "{NEW}"\nin_game = true\n'
            'known_by = "dm"\ncharacters = []\ncontradicts = ""\n')


def fixture_o(root, created=(), updated=(VAEL, THORN, MILL)):
    camp = make_camp(root)
    write_entity(camp, VAEL, "person", "Lord Vael", aliases=("the Baron",), first_seen=OLD,
                 status="Vael fled.", summary="Vael in exile.", tables=alignment_table("ally", OLD))
    write_entity(camp, RANDY, "person", "Randy", first_seen=OLD, status="Randy hides.",
                 summary="Randy the smuggler.", tables=alignment_table("ally", OLD))
    write_entity(camp, MILL, "place", "The Mill", first_seen=OLD, status="Mill shut.",
                 summary="An old mill.", tables=mill_fact())
    write_entity(camp, THORN, "place", "Thornwick", first_seen=OLD, status="Thornwick burns.",
                 summary="A walled town.")
    first = [record(VAEL, "Vael rules.", "Vael the baron."), record(RANDY, "Randy hides.", "Randy the smuggler."),
             record(MILL, "Mill shut.", "An old mill."), record(THORN, "Thornwick is calm.", "A walled town.")]
    stored(camp, OLD, first, created=(VAEL, RANDY, MILL, THORN))
    # Randy is repeated word for word, so the log does not list him; the Mill is listed for a fact only.
    later = [record(VAEL, "Vael fled.", "Vael in exile."), record(RANDY, "Randy hides.", "Randy the smuggler."),
             record(MILL), record(THORN, "Thornwick burns.", "  ")]
    stored(camp, NEW, later, created=created, updated=updated)
    folder_of(camp, MID)
    return camp


NEW_ALIASES = {VAEL: "Vael the Grey", RANDY: "Rand", MILL: "Old Mill", THORN: "Thorn"}


def middle_block():
    records = [record(i, f"Middle status {a}.", f"Middle summary {a}.", aliases=[a])
               for i, a in NEW_ALIASES.items()]
    records.append({"name": "Old Rahim", "kind": "person"})
    return {"entities": records, "facts": [{"about": NAMES[i][0], "text": f"Noted of {a}."}
                                           for i, a in NEW_ALIASES.items()]}


EXPECTED_AFTER_MIDDLE = {
    VAEL: ("Vael fled.", "Vael in exile."),
    RANDY: ("Randy hides.", "Randy the smuggler."),
    MILL: ("Middle status Old Mill.", "Middle summary Old Mill."),
    THORN: ("Thornwick burns.", "Middle summary Thorn."),
}


def assert_the_middle_session_was_added_without_undoing_the_later_one(camp):
    assert {i: texts_of(camp, i) for i in NAMES} == EXPECTED_AFTER_MIDDLE
    for entity_id, alias in NEW_ALIASES.items():
        data = read_entity(camp, entity_id)
        assert alias in data["aliases"], entity_id
        assert f"Noted of {alias}." in [f["text"] for f in data["fact"]], entity_id
    assert read_entity(camp, "person-old-rahim")["name"] == "Old Rahim"
    assert "rejected" not in read_log(camp, MID)


def test_an_older_session_adds_everything_but_the_status_and_summary_a_later_one_gave(tmp_path):
    camp = fixture_o(tmp_path)

    result = save(camp, MID, middle_block())

    assert result.rejected == ()
    assert result.created == ("person-old-rahim",)
    assert sorted(result.updated) == sorted(NAMES)
    assert_the_middle_session_was_added_without_undoing_the_later_one(camp)


def test_ai_notes_for_an_older_session_keep_what_a_later_one_said(tmp_path):
    camp = fixture_o(tmp_path)
    session = folder_of(camp, MID)
    write_transcript(session, session_rows()[:6])
    records = [entity(NAMES[i][0], kind=NAMES[i][1], aliases=(a,), status=f"Middle status {a}.",
                      summary=f"Middle summary {a}.") for i, a in NEW_ALIASES.items()]
    records.append(entity("Old Rahim"))
    facts = [fact(NAMES[i][0], f"Noted of {a}.", 2) for i, a in NEW_ALIASES.items()]
    env = type("Env", (), {"campaign": camp.dir, "session": session})

    result = run_pass(env, FakeComplete({1: reply(block("Middle.", entities=records, facts=facts))}),
                      party=PARTY, game_master="Quinn", now=NOW)

    assert (result.outcome, result.rejected, result.ingest.rejected) == ("done", 0, ())
    assert_the_middle_session_was_added_without_undoing_the_later_one(camp)


def later_record_by(camp, name_record):
    """Vael as stored, with a later saved session whose own record is `name_record`."""
    write_entity(camp, VAEL, "person", "Lord Vael", aliases=("the Baron",), status="Later status.")
    stored(camp, NEW, [{**name_record, "status": "Later status."}], updated=(VAEL,))
    return (VAEL,)


def by_alias(camp):
    return later_record_by(camp, {"name": "the Baron", "kind": "person"})


def by_copied_name(camp):
    return later_record_by(camp, {"name": "Lord Vael (also called: the Baron)", "kind": "person"})


def by_id(camp):
    return later_record_by(camp, {"id": VAEL, "name": "The man in grey", "kind": "person"})


def by_the_name_of_an_entry_since_merged_away(camp):
    from core.memory_merge import merge_entries
    write_store(camp.dir, [ent(VAEL, "Lord Vael", status="Later status."),
                           ent("person-moonshade-man", "Moonshade Man")])
    stored(camp, NEW, [{"name": "Moonshade Man", "kind": "person", "status": "Later status."}],
           updated=("person-moonshade-man",))
    merge_entries(camp.dir, VAEL, "person-moonshade-man", NOW)
    return (VAEL,)


def by_a_name_two_entries_share(camp):
    other = "person-old-vael"
    for entity_id, name in ((VAEL, "Lord Vael"), (other, "Old Vael")):
        write_entity(camp, entity_id, "person", name, aliases=("the Baron",), status="Later status.")
    stored(camp, NEW, [{"name": "the Baron", "kind": "person", "status": "Later status."}])
    return (VAEL, other)


@pytest.mark.parametrize("later", [by_alias, by_copied_name, by_id, by_the_name_of_an_entry_since_merged_away,
                                   by_a_name_two_entries_share])
def test_a_later_session_is_matched_to_an_entry_the_way_a_save_matches_it(tmp_path, later):
    camp = make_camp(tmp_path)
    entity_ids = later(camp)
    names = {VAEL: "Lord Vael", "person-old-vael": "Old Vael"}

    save(camp, MID, {"entities": [{"id": i, "name": names[i], "status": "Middle status."} for i in entity_ids]})

    assert [read_entity(camp, i)["status"] for i in entity_ids] == ["Later status."] * len(entity_ids)


def test_a_record_a_later_session_had_rejected_does_not_protect_the_entry(tmp_path):
    camp = make_camp(tmp_path)
    write_entity(camp, VAEL, "person", "Lord Vael")
    refused = save(camp, NEW, {"entities": [record(VAEL, "Never applied.", alignment="friendly")]})
    assert [reason for _, reason, _ in refused.rejected] == ["invalid_record"]

    save(camp, MID, {"entities": [record(VAEL, "Middle status.", "Middle summary.")]})

    assert texts_of(camp, VAEL) == ("Middle status.", "Middle summary.")


def paste_gone(path):
    path.unlink()


def paste_is_a_folder(path):
    path.unlink()
    path.mkdir()


def paste_has_no_block(path):
    path.write_bytes(b"Only the notes were kept.\n")


def paste_is_not_text(path):
    path.write_bytes(b"\xff\xfe\x00\x81 broken")


@pytest.mark.parametrize("damage", [paste_gone, paste_is_a_folder, paste_has_no_block, paste_is_not_text])
def test_without_a_later_sessions_text_every_entry_its_log_lists_is_left_as_it_is(tmp_path, damage):
    camp = fixture_o(tmp_path, created=(THORN,), updated=(VAEL,))
    damage(memory_dir(camp) / "pastes" / f"{NEW}.md")
    records = [record(i, "Middle status.", "Middle summary.",
                      **({"alignment": "enemy"} if NAMES[i][1] == "person" else {})) for i in NAMES]

    result = save(camp, MID, {"entities": records})

    assert result.rejected == ()
    assert texts_of(camp, VAEL) == ("Vael fled.", "Vael in exile.")
    assert texts_of(camp, THORN) == ("Thornwick burns.", "A walled town.")
    assert alignment_of(camp, VAEL) == [("ally", OLD)]
    assert texts_of(camp, RANDY) == texts_of(camp, MILL) == ("Middle status.", "Middle summary.")
    assert current(camp, RANDY) == "enemy"


def test_a_later_sessions_damaged_log_stops_the_save_before_anything_is_written(tmp_path):
    camp = fixture_o(tmp_path)
    log_path(camp.dir, NEW).write_bytes(b"[")
    before = snapshot(memory_dir(camp))

    with pytest.raises(ValueError) as caught:
        save(camp, MID, middle_block())

    assert_memory_error(caught, "memory_file_unusable", log_path(camp.dir, NEW))
    assert snapshot(memory_dir(camp)) == before


def at(*when):
    return datetime(*when)


# (session folder, start time in its manifest or None) in the order saved; `wins` indexes the status that stays.
ORDERS = [
    pytest.param([(NEW, None), ("Harbour night", at(2025, 9, 25, 19))], 0, id="a-typed-name-dated-earlier"),
    pytest.param([("Harbour night", at(2025, 9, 18, 19)), (MID, None)], 1, id="b-over-an-earlier-typed-name"),
    pytest.param([(NEW, None), (MID, at(2026, 1, 5, 19))], 0, id="c-a-dated-name-beats-its-manifest"),
    pytest.param([(NEW, None), ("2025-09-18 by the mill", at(2026, 1, 5, 19))], 0,
                 id="c-a-name-that-only-begins-with-a-date"),
    pytest.param([("Harbour night", None), (MID, None)], 0, id="d-undated-without-a-manifest-is-latest"),
    pytest.param([(NEW, None), ("Harbour night", None)], 1, id="d-and-may-overwrite-a-dated-one"),
    pytest.param([(OLD, None), (NEW, None), (MID, None), ("2025-10-09_1900", None)], 3,
                 id="e-the-newest-still-applies-after-an-older-one"),
    pytest.param([("Beta", at(2025, 9, 25, 19)), ("Alpha", at(2025, 9, 25, 19))], 0, id="f-a-tie-goes-by-name"),
    pytest.param([("Alpha", at(2025, 9, 25, 19)), ("Beta", at(2025, 9, 25, 19))], 1,
                 id="f-a-tie-goes-by-name-the-other-way"),
]


@pytest.mark.parametrize("sessions, wins", ORDERS)
def test_which_session_is_later_comes_from_its_dated_name_or_else_its_manifest(tmp_path, sessions, wins):
    camp = make_camp(tmp_path)

    for number, (session, start) in enumerate(sessions):
        folder = folder_of(camp, session)
        if start is not None:
            (folder / "manifest.json").write_text(
                json.dumps({"session_start_epoch": start.timestamp(), "ended": True}), encoding="utf-8")
        save(camp, session, {"entities": [record(VAEL, f"Status from save {number}.")]})

    assert read_entity(camp, VAEL)["status"] == f"Status from save {wins}."


def test_a_later_save_that_was_cut_off_does_not_count(tmp_path, monkeypatch):
    camp = make_camp(tmp_path)
    save(camp, OLD, {"entities": [record(VAEL, "Old status.")]})
    with monkeypatch.context() as patch:
        fail_replacing(patch, lambda path: path.parent.name == "log")
        with pytest.raises(OSError):
            save(camp, NEW, {"entities": [record(VAEL, "Cut off status.")]})

    save(camp, MID, {"entities": [record(VAEL, "Middle status.")]})

    assert read_entity(camp, VAEL)["status"] == "Middle status."


def test_saving_a_cut_off_older_session_again_ends_as_an_uncut_save(tmp_path, monkeypatch):
    def prepared(root):
        camp = fixture_o(root)
        write_store(camp.dir, hooks=[hk("hook-heir", "Who is the heir?", session=OLD, updated=OLD)])
        return camp

    later = middle_block()
    later["entities"][0]["alignment"] = "enemy"
    later["hooks"] = [{"seed": "Who is the heir?", "status": "paid_off", "about": ["Randy"]},
                      {"seed": "Where is the bell?"}]
    whole, cut = prepared(tmp_path / "whole"), prepared(tmp_path / "cut")
    save(whole, MID, later)
    with monkeypatch.context() as patch:
        fail_replacing(patch, lambda path: path.parent.name == "log")
        with pytest.raises(OSError):
            save(cut, MID, later)

    save(cut, MID, later)

    def kept(camp):
        return {name: data for name, data in files_under(memory_dir(camp)).items()
                if name.startswith(("entities/", "pastes/")) or name == "hooks.toml"}

    assert kept(cut) == kept(whole)
    assert texts_of(cut, VAEL) == ("Vael fled.", "Vael in exile.")


ALIGNMENTS = [
    pytest.param([("ally", OLD)], "ally", "ally", [("ally", OLD)], id="a-later-repeated-the-current-one"),
    pytest.param([("ally", OLD), ("neutral", NEW)], "neutral", "neutral",
                 [("ally", OLD), ("neutral", NEW), ("enemy", MID)], id="b-later-stored-another"),
    pytest.param([("ally", OLD)], "", "enemy", [("ally", OLD), ("enemy", MID)], id="c-later-said-nothing"),
]


@pytest.mark.parametrize("history, later_said, expected_current, expected_rows", ALIGNMENTS)
def test_an_older_sessions_alignment_joins_the_history_unless_it_would_replace_the_current_one(
        tmp_path, history, later_said, expected_current, expected_rows):
    camp = make_camp(tmp_path)
    write_entity(camp, VAEL, "person", "Lord Vael",
                 tables="".join(alignment_table(value, session) for value, session in history))
    stored(camp, NEW, [record(VAEL, alignment=later_said)])

    save(camp, MID, {"entities": [record(VAEL, alignment="enemy")]})

    assert current(camp, VAEL) == expected_current
    assert sorted(alignment_of(camp, VAEL)) == sorted(expected_rows)


SEED, MINE, THEIRS = "The mill hides a crypt.", "When the party returns.", "When the moon is full."
QUESTS = [
    pytest.param(dict(status="paid_off", trigger=MINE, session=OLD, updated=NEW),
                 ("paid_off", MINE, NEW), id="a-a-later-session-paid-it-off"),
    pytest.param(dict(status="paid_off", trigger="", session=OLD, updated=NEW),
                 ("paid_off", THEIRS, NEW), id="b-a-blank-trigger-is-filled"),
    pytest.param(dict(status="dropped", trigger=MINE, session=OLD, updated=OLD),
                 ("open", THEIRS, MID), id="c-last-changed-by-an-earlier-session"),
    pytest.param(dict(status="paid_off", trigger=MINE, session=NEW, updated=""),
                 ("paid_off", MINE, NEW), id="d-only-noted-by-a-later-session"),
]


@pytest.mark.parametrize("quest, expected", QUESTS)
def test_an_older_session_does_not_reopen_or_reword_a_quest_a_later_one_changed(tmp_path, quest, expected):
    camp = make_camp(tmp_path)
    write_store(camp.dir, [ent(VAEL, "Lord Vael"), ent(RANDY, "Randy")],
                [hk("hook-crypt", SEED, about=(VAEL,), **quest)])
    stored(camp, NEW, [])

    result = save(camp, MID, {"hooks": [{"seed": SEED, "status": "open", "trigger": THEIRS,
                                         "about": ["Randy"]}]})

    (saved,) = read_hooks(camp)
    status, trigger, updated = expected
    assert (saved["status"], saved["trigger"]) == (status, trigger)
    # A blank `updated` may stay blank: the quest's own session is already the later one.
    assert (saved["updated"] or saved["session"]) == updated
    assert saved["about"] == [VAEL, RANDY]
    assert result.rejected == () and result.hooks == ("hook-crypt",)
    assert read_log(camp, MID)["hooks"] == ["hook-crypt"]
